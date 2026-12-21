"""Retain a bounded Windows preview and inspect Signal Catch pixels locally.

Analysis reads only the selected 480x300 preview and an optional local ZIP model.
OpenAI-Codex
"""

from __future__ import annotations

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import datetime
from functools import wraps
import hashlib
import inspect
import json
from math import isfinite
import os
from pathlib import Path
from queue import Empty, Queue
import stat
import sys
import unicodedata
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
import uuid
import webbrowser

from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity, OllamaLocalClient, OllamaLocalError, VerifiedLocalModel,
)
from shadowplayer_worker.privacy.secret_redaction import redact_configured_secrets
from shadowplayer_worker.perception.visual_evaluation import EvaluationCancelled, evaluate_last_segment
from shadowplayer_worker.perception.scope_reading import SignalReviewEvidence
from shadowplayer_worker.teaching.teach_review import filter_teach_review, navigate_teach_review, review_teach_rows
from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive

ANALYSIS_SIZE = (480, 300)
HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS = 30.0
APP_PREFERENCE_SCHEMA = "shadowplayer-app-preferences/1"
HOME_PANEL_MODES = {"quick_links", "recent_projects"}
APP_PAGE_IDS = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")
APP_PAGE_LABELS = {
    "home": "Home",
    "monitor": "Game Monitor",
    "teach": "Teach",
    "imitate": "Imitate",
    "ai_assist": "AI assist",
    "learning_data": "Learning data",
}
HOME_SECTION_LABELS = (
    ("overview", "Overview"),
    ("learning", "Learning and AI"),
    ("scope", "Safety and scope"),
)
DISPLAY_LANGUAGE_CODES = frozenset(("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN"))


def historical_request_wait_remaining(started_at, now, wait_selection=None) -> float:
    """Return a fail-closed, bounded local historical-request wait interval."""
    if type(started_at) not in (int, float) or type(now) not in (int, float):
        return 0.0
    wait_limit = HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS
    if wait_selection is not None:
        try:
            from shadowplayer_worker.providers.historical_review import historical_wait_app_limit
            wait_limit = historical_wait_app_limit(wait_selection)
        except Exception:
            return 0.0
        if type(wait_limit) is not float or wait_limit not in (30.0, 70.0):
            return 0.0
        if type(getattr(wait_selection, "started_at", None)) is not float:
            return 0.0
    try:
        started_at = float(started_at)
        now = float(now)
    except (OverflowError, ValueError):
        return 0.0
    if not isfinite(started_at) or not isfinite(now):
        return 0.0
    if (wait_selection is not None
            and started_at != wait_selection.started_at):
        return 0.0
    if now < started_at:
        return 0.0
    elapsed = min(wait_limit, now - started_at)
    return max(0.0, wait_limit - elapsed)
UI_TEST_SCREEN2_ARGUMENT = "--ui-test-screen2"
UI_TEST_SCREEN2_TITLE = "ShadowPlayer UI Test — Screen 2"
UI_TEST_SCREEN2_GEOMETRY = "1600x900+2000+50"
MAX_MONITOR_LOG_LINES = 200


class _Point(ct.Structure):
    _fields_ = (("x", wt.LONG), ("y", wt.LONG))


class _MonitorInfo(ct.Structure):
    _fields_ = (
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    )


@contextmanager
def thread_dpi_awareness_context(setter):
    """Temporarily use per-monitor awareness on this thread and restore its prior context."""
    if not callable(setter):
        yield False
        return
    setter.argtypes = [ct.c_void_p]
    setter.restype = ct.c_void_p
    previous = setter(ct.c_void_p(-4))
    if not previous:
        yield False
        return
    try:
        yield True
    finally:
        if not setter(previous):
            raise OSError("The previous thread DPI context could not be restored")


def _thread_dpi_scoped_main(function):
    """Keep the UI thread's DPI context scoped through Tk setup and its event loop."""
    @wraps(function)
    def run(argv=None):
        if sys.platform != "win32":
            return function(argv, _dpi_context_active=False)
        user = ct.WinDLL("user32", use_last_error=True)
        setter = getattr(user, "SetThreadDpiAwarenessContext", None)
        with thread_dpi_awareness_context(setter) as active:
            return function(argv, _dpi_context_active=active)
    return run


def _window_geometry_module():
    from shadowplayer_worker.devices import window_geometry
    return window_geometry


def _monitor_handle_value(handle):
    value = getattr(handle, "value", handle)
    maximum = (1 << (ct.sizeof(ct.c_void_p) * 8)) - 1
    if type(value) is not int or not 0 < value <= maximum:
        raise ValueError("The monitor handle is unavailable")
    return value


def learning_io_preflight_actions(teaching_state, teaching_consent, preview_running):
    """Return cleanup actions required before a learning-file operation starts."""
    actions = []
    if teaching_state in ("recording", "paused") or teaching_consent is True:
        actions.append("stop_visual_teaching")
    if preview_running is True:
        actions.append("pause_preview")
    return tuple(actions)


def append_bounded_log(lines, entry, maximum=MAX_MONITOR_LOG_LINES):
    """Append one local event while keeping the exportable log within its bound."""
    if (type(lines) is not list or type(entry) is not str or not entry
            or type(maximum) is not int or maximum < 1):
        raise ValueError("Invalid bounded log entry")
    lines.append(entry)
    del lines[:-maximum]


def format_visual_evaluation(result):
    """Describe held-out counts and denominators without including descriptors."""
    reasons = {
        "no_examples": "The project has no examples.",
        "no_earlier_segment": "Record at least two segments before reviewing.",
        "too_few_training_rows": "Earlier segments have fewer than four examples.",
        "too_few_training_labels": "Earlier segments need at least two labels.",
        "too_few_rows_per_label": "Each earlier label needs at least two examples.",
        "conflicting_training_actions": "Earlier examples have conflicting action directions.",
        "training_rejected": "The temporary model could not use the earlier examples.",
    }
    segments = ", ".join(str(value) for value in result.training_segments) or "None"
    held = str(result.held_out_segment) if result.held_out_segment is not None else "None"
    lines = [
        f"Earlier segments {segments} · {result.training_count} examples",
        f"Held-out segment {held} · {result.held_out_count} examples",
    ]
    if result.reason is not None:
        lines.append(reasons.get(result.reason, "The temporary model is unavailable."))
        return "\n".join(lines)

    def fraction(numerator, denominator):
        return (f"{numerator}/{denominator} ({numerator / denominator:.1%})"
                if denominator else "Not applicable")

    def metrics(title, values):
        answered = values.correct + values.wrong
        error = (f"{values.mean_absolute_error:.3f} across {values.action_answered} replies"
                 if values.mean_absolute_error is not None else "Not applicable")
        return [
            f"{title} · {values.total} examples",
            (f"Taught labels {values.taught} · Correct {values.correct} · Wrong {values.wrong}"
             f" · Unknown {values.unknown} · Conflict {values.conflict}"),
            (f"Label coverage {fraction(answered, values.taught)} · "
             f"Correct across taught examples {fraction(values.correct, values.taught)} · "
             f"Accuracy among replies {fraction(values.correct, answered)}"),
            (f"Untaught labels {values.unseen} · Unknown {values.unseen_unknown}"
             f" · Conflict {values.unseen_conflict} · Accepted {values.unseen_accepted}"),
            (f"Combined action coverage {fraction(values.action_answered, values.action_labeled)} · "
             f"Direction correct {fraction(values.direction_correct, values.action_labeled)}"),
            (f"Label and direction correct "
             f"{fraction(values.label_and_direction_correct, values.action_labeled)} · "
             f"Mean absolute action error {error}"),
        ]

    lines.extend(metrics("All held-out examples", result.all_metrics))
    lines.extend(metrics("Without exact training descriptors", result.nonduplicate_metrics))
    source_names = {"keyboard": "Keyboard", "mouse": "Mouse manual marking", "controller": "Controller"}
    for title, sources in (
        ("All held-out examples", getattr(result, "source_metrics", ())),
        ("Without exact training descriptors", getattr(result, "nonduplicate_source_metrics", ())),
    ):
        for values in sources:
            error = (f"{values.mean_absolute_error:.3f} across {values.answered} replies"
                     if values.mean_absolute_error is not None else "Not applicable")
            lines.extend([
                f"{title} · {source_names.get(values.source, 'Unknown source')}",
                (f"Source-labeled examples {values.labeled} · "
                 f"Action coverage {fraction(values.answered, values.labeled)} · "
                 f"Direction correct {fraction(values.direction_correct, values.labeled)}"),
                (f"Label and direction correct "
                 f"{fraction(values.label_and_direction_correct, values.labeled)} · "
                 f"Mean absolute action error {error}"),
            ])
    lines.append("Exact descriptor matches can come from different images. Nearby frames may inflate results.")
    lines.append("This review does not test live gameplay or send actions.")
    return "\n".join(lines)


def refresh_visual_review_safely(render):
    """Return whether the visual review list could be refreshed without raising."""
    try:
        render()
    except Exception:
        return False
    return True


def run_recent_project_update_safely(action, on_failure):
    """Keep Recent-link UI or preference failures separate from file operations."""
    try:
        return True, action()
    except Exception:
        try:
            on_failure()
        except Exception:
            pass
        return False, None


def run_region_selection_ui_transaction(stage, is_current, publishers, rollback):
    """Publish a one-shot region only while its provisional state remains current."""
    previous = stage()
    try:
        for publish in publishers:
            if is_current() is not True:
                return False
            publish()
        return is_current() is True
    except Exception:
        try:
            still_current = is_current() is True
        except Exception:
            still_current = False
        if still_current:
            rollback(previous)
        return False


def close_region_delivery_image_once(images, image):
    """Close a tracked image at most once and forget it after delivery rejection."""
    entry = images.get(id(image))
    if entry is not None and entry[0] is image:
        if entry[1]:
            return False
        entry[1] = True
    close = getattr(image, "close", None)
    try:
        if callable(close):
            close()
    except Exception:
        pass
    return True


def release_region_delivery_image(images, image, current_frame):
    """Reject a stale delivery without closing an image now owned by a newer frame."""
    entry = images.get(id(image))
    if image is current_frame:
        if entry is not None and entry[0] is image:
            images.pop(id(image), None)
        return False
    try:
        close_region_delivery_image_once(images, image)
    finally:
        entry = images.get(id(image))
        if entry is not None and entry[0] is image:
            images.pop(id(image), None)
    return True


def parse_startup_options(argv=None):
    """Parse the hidden, isolated UI placement option without changing normal launch behavior."""
    parser = argparse.ArgumentParser(prog="shadowplayer-scope-preview")
    parser.add_argument(UI_TEST_SCREEN2_ARGUMENT, action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def window_presentation(ui_test_screen2=False):
    """Return the window title and geometry for a normal or Screen 2 test launch."""
    if ui_test_screen2:
        return UI_TEST_SCREEN2_TITLE, UI_TEST_SCREEN2_GEOMETRY
    return "ShadowPlayer", "1600x900"


def page_transition_actions(previous, target):
    """Return the cleanup or restore actions required before changing app pages."""
    if target not in APP_PAGE_IDS:
        raise ValueError("Unknown ShadowPlayer page")
    if previous == target:
        return ()
    actions = []
    if previous in ("teach", "imitate"):
        actions.append("stop_play")
    if previous == "monitor" and target == "ai_assist":
        actions.append("pause_scope")
    elif previous in ("monitor", "ai_assist") and target not in ("monitor", "ai_assist"):
        actions.append("clear_scope")
    elif previous == "ai_assist" and target == "monitor":
        actions.append("restore_scope")
    return tuple(actions)


def format_example_removal_status(removed_count, ai_removed, remaining_count,
                                  play_style_ready, temporal_available):
    """Describe the reviewed-row removal outcome without mislabeling manual data as AI."""
    if remaining_count == 0:
        if ai_removed:
            return (
                "All selected reviewed AI labels were withdrawn. No training rows remain; "
                "PlayStyle Imitate is disabled."
            )
        return (
            f"Removed {removed_count} selected example(s). No training rows remain; "
            "PlayStyle Imitate is disabled."
        )
    message = f"Removed {removed_count} example(s) and rebuilt the remaining policy data. "
    if not play_style_ready:
        message += "The PlayStyle model is untrained; PlayStyle Imitate stays disabled. "
    message += (
        "The temporal model is unavailable." if not temporal_available else
        "The temporal policy was rebuilt from its retained labeled rows."
    )
    return message


def _practice_teach_handoff_kind(outcome, result, *, phase, steps,
                                 context_current, outcome_matches,
                                 authorized=False, scope_current=False):
    """Classify only current Practice terminal states that may enter Teach review."""
    if context_current is not True or outcome_matches is not True:
        return None
    if authorized is not True or scope_current is not True:
        return None
    completed = getattr(outcome, "completed", None)
    if (completed is True and phase == "complete"
            and getattr(result, "success", None) is True
            and type(steps) is int and steps == 18):
        return "complete"
    rows = getattr(outcome, "rows", None)
    sources = getattr(outcome, "sample_sources", None)
    if (completed is False and phase == "complete"
            and getattr(result, "success", None) is False
            and getattr(result, "reason", None) == "miss"
            and getattr(result, "steps", None) == 18
            and type(steps) is int and steps == 18
            and getattr(outcome, "reason", None) == "stop"
            and type(rows) is tuple and len(rows) == 18
            and type(sources) is tuple and len(sources) == 18):
        return "miss"
    return None


_TEACH_REVIEW_SOURCES = {
    "manual_keyboard": "Keyboard",
    "manual_pointer": "Pointer",
    "manual_game_controller": "Game controller",
    "mixed": "Mixed sources",
}


def _teach_review_action(action):
    if type(action) is int:
        return {-1: "Left (integer)", 0: "Zero (integer)", 1: "Right (integer)"}[action]
    direction = "Left" if action < 0 else "Right" if action > 0 else "Zero"
    return f"{direction} ({abs(action):.6g}, continuous)"


def _teach_review_detail(review, index):
    row = review.rows[index]
    lines = [
        f"Original row {index + 1} of {len(review.rows)}. "
        f"Time {row.timestamp:.6f} s. Position {row.dx:.3f}, {row.dy:.3f} px.",
        f"{_teach_review_action(row.action)}. Source {_TEACH_REVIEW_SOURCES[row.source]}.",
    ]
    if row.previous_index is None:
        lines.append("There is no previous observation.")
    else:
        previous = review.rows[row.previous_index]
        lines.append(
            f"Previous row {previous.index + 1} was {_teach_review_action(previous.action)} "
            f"from {_TEACH_REVIEW_SOURCES[previous.source]}. "
            f"Its time was {previous.timestamp:.6f} s and its position was "
            f"{previous.dx:.3f}, {previous.dy:.3f} px. "
            f"The observations are {row.elapsed_ms:.3f} ms apart."
        )
        if row.segment_start:
            lines.append("A skipped interval starts a new segment. No movement change is inferred.")
        else:
            lines.append(f"Position change {row.delta_dx:+.3f}, {row.delta_dy:+.3f} px.")
    if row.source_changed:
        lines.append("The recorded source changed. Device movement cannot be inferred.")
    if row.reversal:
        lines.append("Adjacent observations have opposite nonzero directions.")
    elif row.direction_changed:
        lines.append("The observed direction changed.")
    elif row.magnitude_changed:
        lines.append("The continuous amount changed in the same direction.")
    if row.entered_zero:
        lines.append("The observation entered a zero interval.")
    elif row.left_zero:
        lines.append("The observation left a zero interval.")
    return "\n".join(lines)


class TeachReviewTable:
    """Render a bounded review in cancellable batches without owning learning data."""

    def __init__(self, review, tree, *, after, cancel, is_current, on_detail, on_count):
        self.review = review
        self.tree = tree
        self.after = after
        self.cancel = cancel
        self.is_current = is_current
        self.on_detail = on_detail
        self.on_count = on_count
        self.indices = ()
        self.visible = set()
        self.generation = 0
        self.timer = None
        self.closed = False
        self.wanted = None

    def _valid(self, generation):
        try:
            return not self.closed and generation == self.generation and self.is_current()
        except Exception:
            return False

    def _cancel_timer(self):
        if self.timer is not None:
            try:
                self.cancel(self.timer)
            except Exception:
                pass
            self.timer = None

    def close(self):
        self.closed = True
        self.generation += 1
        self._cancel_timer()
        self.wanted = None
        self.visible.clear()

    def invalidate(self):
        self.close()
        try:
            children = self.tree.get_children()
            if children:
                self.tree.delete(*children)
            self.on_detail("")
            self.on_count("This review is no longer available.")
        except Exception:
            pass

    def set_filter(self, view="all", source=None):
        if not self._valid(self.generation):
            self.invalidate()
            return
        indices = filter_teach_review(self.review, view=view, source=source)
        self.generation += 1
        self._cancel_timer()
        self.indices = indices
        self.visible = set(indices)
        self.wanted = indices[0] if indices else None
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self.on_detail("")
        self.on_count(f"Showing {len(indices)} of {len(self.review.rows)} original rows.")
        self._render(self.generation, 0)

    def _render(self, generation, start):
        if not self._valid(generation):
            if generation == self.generation:
                self.invalidate()
            return
        self.timer = None
        end = min(start + 64, len(self.indices))
        for index in self.indices[start:end]:
            row = self.review.rows[index]
            self.tree.insert("", "end", iid=f"row-{index + 1}", values=(
                index + 1, f"{row.timestamp:.6f}", _teach_review_action(row.action),
                f"{row.dx:.3f}", f"{row.dy:.3f}", _TEACH_REVIEW_SOURCES[row.source],
                "Segment start" if row.segment_start else "Reversal" if row.reversal
                else "Direction changed" if row.direction_changed else "Amount changed"
                if row.magnitude_changed else "",
            ))
            if index == self.wanted:
                self._select(index)
                self.wanted = None
        if end < len(self.indices):
            self.timer = self.after(1, lambda: self._render(generation, end))

    def _select(self, index):
        iid = f"row-{index + 1}"
        self.tree.selection_set(iid)
        self.tree.see(iid)
        self.on_detail(_teach_review_detail(self.review, index))

    def selection_changed(self):
        if not self._valid(self.generation):
            self.invalidate()
            return
        selected = self.tree.selection()
        try:
            index = int(selected[0].removeprefix("row-")) - 1 if selected else -1
        except (ValueError, AttributeError):
            index = -1
        self.on_detail(_teach_review_detail(self.review, index) if index in self.visible else "")

    def navigate(self, step):
        if not self._valid(self.generation):
            self.invalidate()
            return
        selected = self.tree.selection()
        current = int(selected[0][4:]) - 1 if selected else None
        index = navigate_teach_review(self.indices, current, step)
        if index is not None:
            if self.tree.exists(f"row-{index + 1}"):
                self._select(index)
            else:
                self.wanted = index


def format_teach_round_outcome(outcome, *, practice_miss=False):
    """Summarize a bounded Teach supplement without changing the active model."""
    round_id = getattr(outcome, "round_id", None)
    base_revision = getattr(outcome, "base_revision", None)
    rows = getattr(outcome, "rows", None)
    sources = getattr(outcome, "sample_sources", None)
    completed = getattr(outcome, "completed", None)
    reason = getattr(outcome, "reason", None)
    if (type(round_id) is not int or round_id < 1
            or type(base_revision) is not int or base_revision < 0
            or type(rows) is not tuple or type(sources) is not tuple
            or len(rows) != len(sources) or type(completed) is not bool
            or type(reason) is not str or not reason):
        raise ValueError("Invalid Teach supplement review data")
    omitted = getattr(outcome, "omitted_count", 0)
    if type(omitted) is not int or omitted < 0 or len(rows) + omitted > 2048:
        raise ValueError("Invalid Teach observation counts")
    practice_miss = practice_miss is True
    if (practice_miss and (completed is not False or reason != "stop"
                           or len(rows) != 18)):
        raise ValueError("Invalid Practice miss review data")

    source_labels = {
        "manual_keyboard": "keyboard",
        "manual_pointer": "pointer",
        "manual_game_controller": "controller",
        "mixed": "mixed sources",
    }
    source_counts = {}
    action_counts = {"left": 0, "neutral": 0, "right": 0, "continuous": 0}
    for row, source in zip(rows, sources):
        if (type(row) is not tuple or len(row) != 4
                or type(source) is not str or source not in source_labels):
            raise ValueError("Invalid Teach supplement row")
        source_counts[source] = source_counts.get(source, 0) + 1
        action = row[3]
        if type(action) is int and action in (-1, 0, 1):
            action_counts[{-1: "left", 0: "neutral", 1: "right"}[action]] += 1
        elif type(action) is float and isfinite(action) and -1 <= action <= 1:
            action_counts["continuous"] += 1
        else:
            raise ValueError("Invalid Teach supplement action")

    source_summary = ", ".join(
        f"{source_labels[source]} {count}"
        for source, count in sorted(source_counts.items())
    ) or "no rows"
    action_summary = ", ".join(
        f"{label} {count}" for label, count in action_counts.items() if count
    ) or "no actions"
    if practice_miss:
        state = "missed at landing review"
        eligibility = "This 18-step miss is inspect-only and cannot be appended or trained."
    else:
        state = "complete" if completed else f"interrupted ({reason})"
        eligibility = (
            "This round can be reviewed for an explicit append."
            if completed else
            "This round is inspect-only and cannot be appended."
        )
    unchanged = (
        "The active model and saved rows remain unchanged."
        if not completed else
        "The active model and saved rows remain unchanged until explicit confirmation."
    )
    counts = (
        f"Observed {len(rows) + omitted} frames. Kept {len(rows)} learning rows. "
        f"Skipped {omitted} uncertain intervals. " if omitted else ""
    )
    if completed and not rows:
        eligibility = "No learning rows were retained. This result cannot be appended."
    return (
        f"Supplement round {round_id} is {state} with {len(rows)} row(s). "
        f"{counts}Sources: {source_summary}. Actions: {action_summary}. "
        f"{eligibility} {unchanged}"
    )


def format_teach_append_preview(current_state, plan):
    """Show the exact in-memory change proposed by a prepared Teach append."""
    current_model = getattr(current_state, "play_style", None)
    candidate_state = getattr(plan, "state", None)
    candidate_model = getattr(candidate_state, "play_style", None)
    outcome = getattr(plan, "outcome", None)
    if (current_model is None or candidate_model is None
            or type(getattr(current_state, "revision", None)) is not int
            or type(getattr(candidate_state, "revision", None)) is not int
            or type(getattr(plan, "added_count", None)) is not int
            or type(getattr(plan, "temporal_added", None)) is not int
            or type(getattr(plan, "committable", None)) is not bool
            or type(getattr(plan, "temporal_message", None)) is not str):
        raise ValueError("Invalid Teach append preview")
    outcome_text = format_teach_round_outcome(outcome)
    current_count = current_model.sample_count
    candidate_count = candidate_model.sample_count
    remaining = candidate_model.CAPACITY - candidate_count
    if remaining < 0:
        raise ValueError("Teach append preview exceeds PlayStyle capacity")
    if not plan.committable:
        return (
            f"{outcome_text}\nNo model change is available for this interrupted round. "
            "The pending rows may only be discarded."
        )
    return (
        f"{outcome_text}\n"
        f"PlayStyle samples: {current_count} → {candidate_count} "
        f"({plan.added_count} added, {remaining} capacity remaining). "
        f"Readiness: {'ready' if current_model.ready else 'untrained'} → "
        f"{'ready' if candidate_model.ready else 'untrained'}. "
        f"Temporal rows added: {plan.temporal_added}. {plan.temporal_message} "
        "This is a pending candidate; confirm before replacing the active learning state."
    )


def callable_accepts_keyword(function, keyword):
    """Return whether a callable declares a keyword or accepts arbitrary keywords."""
    if type(keyword) is not str or not keyword:
        return False
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == keyword or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def run_teach_round_ui_update(update, fallback=None):
    """Keep nonessential Teach review rendering failures out of data transactions."""
    try:
        update()
        return True
    except Exception:
        if callable(fallback):
            try:
                fallback()
            except Exception:
                pass
        return False


def run_teach_policy_state_sync(sync_state, update):
    """Mark synchronous controller policy updates so their quality mirror is not a new edit."""
    if type(sync_state) is not list or len(sync_state) != 1 or not callable(update):
        raise ValueError("Invalid Teach policy synchronization state")
    sync_state[0] = True
    try:
        return update()
    finally:
        sync_state[0] = False


def is_teach_policy_quality_mirror(syncing, summary, current_quality):
    """Identify only the quality value mirrored by a synchronous policy replacement."""
    return syncing is True and summary == current_quality


def sample_sources_require_v5(sample_sources):
    """Use row-level provenance when one package-wide source is insufficient."""
    sources = tuple(sample_sources)
    return bool(
        sources
        and (
            len(set(sources)) > 1
            or "mixed" in sources
            or "reviewed_ai_annotation" in sources
        )
    )


def learning_model_row_snapshot(model):
    """Capture all recorded rows and read frozen rows only when the model is ready."""
    if model is None:
        raise ValueError("No learning model is available")
    ready = bool(getattr(model, "ready", False))
    recorded_samples = getattr(model, "recorded_samples", None)
    if not callable(recorded_samples):
        raise ValueError("The learning model cannot provide its recorded rows")
    recorded = tuple(recorded_samples())
    trained = ()
    if ready:
        trained_samples = getattr(model, "trained_samples", None)
        if not callable(trained_samples):
            raise ValueError("The ready learning model cannot provide its trained rows")
        trained = tuple(trained_samples())
    return ready, recorded, trained


def typed_export_state_digest(value):
    """Fingerprint bounded export state without Python's bool/int/float equality shortcuts."""
    visited = [0]
    encoded_bytes = [0]
    digest = hashlib.sha256()
    buffer = bytearray()
    buffer_limit = 64 * 1024

    def emit(data):
        encoded_bytes[0] += len(data)
        if encoded_bytes[0] > 64 * 1024 * 1024:
            raise ValueError("Export state exceeds the bounded digest limit")
        prefix = len(data).to_bytes(8, "big")
        if len(prefix) + len(data) > buffer_limit:
            if buffer:
                digest.update(buffer)
                buffer.clear()
            digest.update(prefix)
            digest.update(data)
            return
        if len(buffer) + len(prefix) + len(data) > buffer_limit:
            digest.update(buffer)
            buffer.clear()
        buffer.extend(prefix)
        buffer.extend(data)

    def visit(item, depth=0):
        visited[0] += 1
        if visited[0] > 1_000_000 or depth > 32:
            raise ValueError("Export state exceeds the bounded snapshot limit")
        if item is None:
            emit(b"none")
            return
        if type(item) is bool:
            emit(b"bool:true" if item else b"bool:false")
            return
        if type(item) is int:
            if item.bit_length() > 1_000_000:
                raise ValueError("Export state contains an oversized integer")
            emit(b"int")
            emit(str(item).encode("ascii"))
            return
        if type(item) is float:
            emit(b"float")
            emit(item.hex().encode("ascii"))
            return
        if type(item) is str:
            if len(item) > 1_048_576:
                raise ValueError("Export state contains an oversized text value")
            emit(b"str")
            emit(item.encode("utf-8", "surrogatepass"))
            return
        if type(item) is bytes:
            if len(item) > 8 * 1024 * 1024:
                raise ValueError("Export state contains an oversized byte value")
            emit(b"bytes")
            emit(item)
            return
        if is_dataclass(item) and not isinstance(item, type):
            emit(b"dataclass")
            emit(type(item).__module__.encode("utf-8", "backslashreplace"))
            emit(type(item).__qualname__.encode("utf-8", "backslashreplace"))
            item_fields = fields(item)
            emit(str(len(item_fields)).encode("ascii"))
            for field in item_fields:
                emit(field.name.encode("utf-8", "backslashreplace"))
                visit(getattr(item, field.name), depth + 1)
            return
        if type(item) in (tuple, list):
            if (type(item) is tuple and len(item) >= 16
                    and all(type(child) is int and 0 <= child <= 255 for child in item)):
                visited[0] += len(item)
                if visited[0] > 1_000_000:
                    raise ValueError("Export state exceeds the bounded snapshot limit")
                emit(b"tuple:byte-int")
                emit(str(len(item)).encode("ascii"))
                emit(bytes(item))
                return
            emit(b"tuple" if type(item) is tuple else b"list")
            emit(str(len(item)).encode("ascii"))
            for child in item:
                visit(child, depth + 1)
            return
        if type(item) is dict:
            emit(b"dict")
            emit(str(len(item)).encode("ascii"))
            for key, child in item.items():
                visit(key, depth + 1)
                visit(child, depth + 1)
            return
        if type(item) in (set, frozenset):
            emit(b"set" if type(item) is set else b"frozenset")
            emit(str(len(item)).encode("ascii"))
            for child in item:
                visit(child, depth + 1)
            return
        emit(b"identity")
        emit(type(item).__module__.encode("utf-8", "backslashreplace"))
        emit(type(item).__qualname__.encode("utf-8", "backslashreplace"))
        emit(str(id(item)).encode("ascii"))

    visit(value)
    if buffer:
        digest.update(buffer)
    return digest.hexdigest()


def read_export_bytes_bounded(path, expected_length):
    """Read at most the confirmed byte count plus one to verify a new export."""
    if (type(expected_length) is not int or expected_length < 0
            or expected_length > 64 * 1024 * 1024):
        raise ValueError("The expected export length is invalid")
    target = Path(path)

    def regular_non_reparse(details):
        attributes = getattr(details, "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return stat.S_ISREG(details.st_mode) and not attributes & reparse_flag

    def identity(details):
        return details.st_dev, details.st_ino

    before = target.lstat()
    if not regular_non_reparse(before):
        raise OSError("The export output is not a regular file")
    before_identity = identity(before)
    with target.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if not regular_non_reparse(opened) or identity(opened) != before_identity:
            raise OSError("The export output identity changed before readback")
        actual = stream.read(expected_length + 1)
        after_handle = os.fstat(stream.fileno())
    after = target.lstat()
    if (not regular_non_reparse(after_handle) or not regular_non_reparse(after)
            or identity(after_handle) != before_identity
            or identity(after) != before_identity):
        raise OSError("The export output identity changed during readback")
    return actual


def verify_exported_bytes(path, expected):
    """Return a small result code after bounded readback of a confirmed output."""
    if type(expected) is not bytes:
        raise ValueError("The expected export must be bytes")
    try:
        actual = read_export_bytes_bounded(path, len(expected))
    except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
        return "unreadable"
    return "verified" if len(actual) == len(expected) and actual == expected else "mismatch"


def learning_export_rows_align(recorded, trained, examples):
    """Require exact row order and typed actions before a learning ZIP is offered."""
    try:
        recorded = tuple(recorded)
        trained = tuple(trained)
        examples = tuple(examples)
        if not recorded or len(recorded) != len(trained) or len(recorded) != len(examples):
            return False
        example_ids = tuple(item.example_id for item in examples)
        if (any(type(value) is not str or not value for value in example_ids)
                or len(set(example_ids)) != len(example_ids)):
            return False

        def number(value):
            if type(value) not in (int, float):
                return None
            try:
                result = float(value)
            except OverflowError:
                return None
            return result if isfinite(result) else None

        previous_timestamp = None
        for recorded_row, trained_row, example in zip(recorded, trained, examples):
            if (len(recorded_row) != 4 or len(trained_row) != 4
                    or len(example.row) != 4):
                return False
            for column in range(3):
                values = tuple(number(row[column]) for row in
                               (recorded_row, trained_row, example.row))
                if any(value is None for value in values) or not values[0] == values[1] == values[2]:
                    return False
            timestamp, dx, dy = number(recorded_row[0]), number(recorded_row[1]), number(recorded_row[2])
            if (timestamp is None or timestamp < 0 or dx is None or dy is None or dy < 0
                    or (previous_timestamp is not None and timestamp < previous_timestamp)):
                return False
            previous_timestamp = timestamp
            actions = (recorded_row[3], trained_row[3], example.row[3])
            if (type(actions[0]) not in (int, float)
                    or any(type(action) is not type(actions[0]) for action in actions)
                    or any(type(action) is bool for action in actions)
                    or not actions[0] == actions[1] == actions[2]):
                return False
            try:
                action_value = float(actions[0])
            except OverflowError:
                return False
            if not isfinite(action_value) or not -1 <= action_value <= 1:
                return False
        return True
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


def temporal_export_mapping(checkpoint, trained_rows, examples):
    """Match a frozen temporal checkpoint to its ordered, reviewed integer rows."""
    try:
        temporal_examples = tuple(
            (index, item) for index, item in enumerate(examples)
            if item.temporal_order is not None
        )
        if checkpoint is None:
            return () if not temporal_examples else None
        if type(checkpoint) is not dict:
            return None
        rows = checkpoint.get("samples")
        segments = checkpoint.get("segments")
        if (type(rows) is not list or type(segments) is not list
                or len(rows) != len(segments) or len(rows) != len(temporal_examples)):
            return None
        indices = tuple(index for index, _item in temporal_examples)
        if tuple(item.temporal_order for _index, item in temporal_examples) != tuple(range(len(rows))):
            return None
        if any(type(item.temporal_segment) is not int
               or item.temporal_segment != segments[order]
               for order, (_index, item) in enumerate(temporal_examples)):
            return None
        if not rows:
            return None

        def number(value):
            if type(value) not in (int, float):
                return None
            try:
                converted = float(value)
            except OverflowError:
                return None
            return converted if isfinite(converted) else None

        first_time = number(trained_rows[indices[0]][0])
        if first_time is None:
            return None
        for temporal_row, (index, item) in zip(rows, temporal_examples):
            source_row = trained_rows[index]
            if type(temporal_row) not in (list, tuple) or len(temporal_row) != 4:
                return None
            values = tuple(number(value) for value in temporal_row)
            source_values = tuple(number(value) for value in source_row[:3])
            if (any(value is None for value in values + source_values)
                    or not values[0] == source_values[0] - first_time
                    or not values[1:3] == source_values[1:3]
                    or type(temporal_row[3]) is not int
                    or type(source_row[3]) is not int
                    or temporal_row[3] != source_row[3]
                    or item.row[3] != source_row[3]
                    or type(item.row[3]) is not int):
                return None
        return indices
    except (AttributeError, IndexError, TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class AnalysisResult:
    source: str
    source_rect: tuple[int, int, int, int]
    source_size: tuple[int, int]
    dx: float
    dy: float
    visual_action: int
    model_action: int | float | None
    model_source: str | None
    model_samples: int | None
    model_kind: str | None = None
    model_note: str | None = None


@dataclass(frozen=True)
class PreviewCaptureStamp:
    """Keep capture time separate from the later UI delivery time."""

    wall_time: str
    elapsed_ms: int
    captured_at_monotonic: float | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class ScreenReviewContext:
    """Identify one reviewed frame without retaining the frame or project data."""

    source_generation: int
    frame_id: int
    captured_at_ms: int
    scope_revision: int
    frame_identity: int
    frame_size: tuple[int, int]
    masks: tuple[tuple[int, int, int, int], ...]
    projects: tuple[
        tuple[
            int,
            tuple[int, int, int, int],
            tuple[float, float, float, float],
            tuple[int, tuple[int, ...]],
        ],
        ...,
    ]


def relative_capture_milliseconds(scope_origin, captured_at):
    """Return elapsed monotonic milliseconds for the actual capture completion."""
    if (type(scope_origin) not in (int, float)
            or type(captured_at) not in (int, float)
            or not isfinite(scope_origin) or not isfinite(captured_at)
            or scope_origin < 0 or captured_at < scope_origin):
        raise ValueError("Capture timestamps must be finite and ordered monotonic values")
    return max(0, int(round((captured_at - scope_origin) * 1000)))


def make_preview_capture_stamp(scope_origin, captured_at, wall_time):
    """Bind wall-clock display text to the actual monotonic capture completion."""
    if type(wall_time) is not str or not wall_time:
        raise ValueError("Capture wall time must be a non-empty string")
    return PreviewCaptureStamp(
        wall_time, relative_capture_milliseconds(scope_origin, captured_at), captured_at,
    )



def keyboard_direction_suggestion_from_prediction(prediction, token, current_token, selected_source):
    """Translate one exact supported keyboard prediction for the one-step gate."""
    try:
        from shadowplayer_worker.teaching.visual_teaching import VisualPrediction
        from shadowplayer_worker.app.window_action_ui import KeyboardDirectionSuggestion
    except ImportError:
        return None
    if (type(prediction) is not VisualPrediction or type(token) is not object
            or token is not current_token or type(selected_source) is not str
            or selected_source != "keyboard"):
        return None
    if (type(prediction.status) is not str or prediction.status != "supported"
            or type(prediction.action_source) is not str or prediction.action_source != "keyboard"
            or type(prediction.action_reason) is not str or prediction.action_reason != "supported"
            or type(prediction.action_support_count) is not int
            or prediction.action_support_count < 2
            or type(prediction.action) not in (int, float)
            or not isfinite(prediction.action)):
        return None
    if prediction.action == -1:
        action = -1
    elif prediction.action == 1:
        action = 1
    else:
        return None
    return KeyboardDirectionSuggestion(
        status="supported", action_source="keyboard", action_reason="supported",
        action_support_count=prediction.action_support_count, action=action, token=token,
    )


def build_selected_window_action_context(
    target, frame, source_rect, source_size, masks, *,
    scope_generation, frame_id, captured_at, direction, application_pid=None,
):
    """Bind one paused masked frame to a verified selected-window direction context."""
    from shadowplayer_worker.devices.window_action import (
        Direction, WindowActionContext, WindowIdentitySnapshot,
    )
    if type(target) is not Target or frame is None:
        raise ValueError("A retained selected-window frame is required")
    frame_size = getattr(frame, "size", None)
    if (type(frame_size) is not tuple or len(frame_size) != 2
            or any(type(value) is not int or value <= 0 for value in frame_size)
            or frame_size[0] > 8192 or frame_size[1] > 8192
            or frame_size[0] * frame_size[1] > 16_777_216):
        raise ValueError("The retained frame size is invalid")
    if (type(source_rect) is not tuple or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)
            or type(source_size) is not tuple or len(source_size) != 2
            or any(type(value) is not int for value in source_size)):
        raise ValueError("The selected frame bounds do not match the retained image")
    left, top, right, bottom = source_rect
    client_size = getattr(target, "size", None)
    if (type(client_size) is not tuple or len(client_size) != 2
            or any(type(value) is not int or value <= 0 for value in client_size)
            or source_size != client_size
            or not (0 <= left < right <= client_size[0]
                    and 0 <= top < bottom <= client_size[1])
            or (right - left, bottom - top) != frame_size):
        raise ValueError("The selected frame is outside the current client area")
    if type(masks) not in (tuple, list) or len(masks) > 64:
        raise ValueError("The selected frame masks are invalid")
    translated = []
    for mask in masks:
        if (type(mask) not in (tuple, list) or len(mask) != 4
                or any(type(value) is not int for value in mask)):
            raise ValueError("A selected frame mask has invalid bounds")
        x1, y1, x2, y2 = mask
        if not (0 <= x1 < x2 <= frame_size[0] and 0 <= y1 < y2 <= frame_size[1]):
            raise ValueError("A selected frame mask is outside the retained image")
        translated.append((left + x1, top + y1, left + x2, top + y2))
    if (type(scope_generation) is not int or not 0 < scope_generation < 2**63
            or type(frame_id) is not int or not 0 < frame_id < 2**63
            or type(captured_at) not in (int, float)
            or not isfinite(captured_at) or captured_at < 0
            or type(direction) is not Direction):
        raise ValueError("The selected frame action metadata is invalid")
    if application_pid is None:
        application_pid = os.getpid()
    identity = WindowIdentitySnapshot.from_selected_target(target)
    return WindowActionContext(
        target=identity, application_pid=application_pid,
        source_rect=source_rect, masks=tuple(translated),
        scope_generation=scope_generation, frame_id=frame_id,
        direction=direction, captured_at=captured_at,
    )

def _pixel_union_area(rectangles):
    """Return the exact integer area covered by a bounded set of rectangles."""
    rects = tuple(rectangles)
    if not rects:
        return 0
    x_edges = sorted({edge for rect in rects for edge in (rect[0], rect[2])})
    area = 0
    for left, right in zip(x_edges, x_edges[1:]):
        intervals = sorted(
            (top, bottom) for x0, top, x1, bottom in rects
            if x0 < right and x1 > left
        )
        covered = 0
        start = end = None
        for top, bottom in intervals:
            if start is None:
                start, end = top, bottom
            elif top <= end:
                end = max(end, bottom)
            else:
                covered += end - start
                start, end = top, bottom
        if start is not None:
            covered += end - start
        area += (right - left) * covered
    return area


def visible_vision_pixel_count(frame_size, masks):
    """Validate a bounded mask set and reject requests with no visible pixels."""
    if (not isinstance(frame_size, (tuple, list)) or len(frame_size) != 2
            or any(type(value) is not int for value in frame_size)
            or not (1 <= frame_size[0] <= 8192 and 1 <= frame_size[1] <= 8192)
            or frame_size[0] * frame_size[1] > 16_000_000):
        raise ValueError("The selected image dimensions are invalid")
    if not isinstance(masks, (tuple, list)) or len(masks) > 64:
        raise ValueError("The exclusion mask list is invalid")
    checked = []
    width, height = frame_size
    for rect in masks:
        if (not isinstance(rect, (tuple, list)) or len(rect) != 4
                or any(type(value) is not int for value in rect)):
            raise ValueError("An exclusion mask has invalid bounds")
        left, top, right, bottom = rect
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("An exclusion mask is outside the selected image")
        checked.append(tuple(rect))
    visible = width * height - _pixel_union_area(checked)
    if visible <= 0:
        raise ValueError("The selected image is fully covered by exclusion masks")
    return visible


def _safe_visual_display_text(value):
    """Hide invisible-only text and remove format/control characters from display."""
    if not isinstance(value, str):
        return "[Invalid text omitted]"
    visible = "".join(
        character for character in value
        if unicodedata.category(character) not in ("Cf", "Cs")
        and unicodedata.category(character) not in ("Cc", "Zl", "Zp")
    )
    if not any(not character.isspace() for character in visible):
        return "[No visible text]"
    return visible


def _safe_visual_value(value):
    """Format only bounded JSON scalar values and sanitize untrusted strings."""
    if isinstance(value, str):
        return _safe_visual_display_text(value)
    if type(value) is int:
        return str(value)
    if type(value) is float and isfinite(value):
        return repr(value)
    return "[Invalid value omitted]"


def _model_confidence_text(value):
    """Keep the model's reported confidence distinct from the app evidence threshold."""
    if (type(value) not in (int, float) or not isfinite(value)
            or not 0.0 <= value <= 1.0):
        return "unavailable"
    return repr(value)


def visual_action_review_is_allowed(result, verification, signal_evidence=None):
    """Require both measured marker roles before accepting a vision suggestion."""
    modality = getattr(result, "modality", None)
    if modality == "text":
        return True
    if modality != "vision":
        return False
    return (type(signal_evidence) is SignalReviewEvidence
            and signal_evidence.verification is verification and signal_evidence.sufficient is True)


def signal_review_context(frame, frame_id, captured_ms, generation, config, target,
                          source, rect, masks, page):
    """Bind evidence to the current request scope without retaining another image."""
    return (id(frame), frame_id, captured_ms, generation, id(config), id(target), id(source),
            tuple(rect) if rect is not None else None, tuple(masks), page)


def current_signal_review_evidence(binding, token, result, verification, context):
    """Return evidence only for the exact published result and current scope."""
    if (not isinstance(binding, tuple) or len(binding) != 5
            or type(token) is not int or binding[0] != token or binding[1] is not result
            or binding[2] is not verification or binding[4] != context):
        return None
    return binding[3]


def _format_verified_area(label, *, size, mask_area, visible_area,
                          observation_area, unobserved_area):
    if (not isinstance(size, (tuple, list)) or len(size) != 2
            or any(type(value) is not int or value <= 0 for value in size)
            or any(type(value) is not int or value < 0 for value in (
                mask_area, visible_area, observation_area, unobserved_area,
            ))
            or mask_area + visible_area != size[0] * size[1]
            or observation_area + unobserved_area != visible_area
            or observation_area > visible_area):
        raise ValueError("The verified pixel-area summary is inconsistent")
    percentage = observation_area / visible_area if visible_area else 0.0
    return (
        f"{label} {size[0]}×{size[1]:,}: {mask_area:,} masked pixels; "
        f"{visible_area:,} unmasked pixels; {observation_area:,} px of "
        f"model-provided observation-box union ({percentage:.1%} of unmasked pixels); "
        f"{unobserved_area:,} unobserved unmasked pixels remain unknown."
    )


def format_visual_observation_review(result, verification, *, source_size,
                                     png_size, frame_change_summary=None):
    """Format verified pixel bounds and unknown areas without claiming full understanding."""
    if verification is None:
        raise ValueError("A verified visual response is required")
    observations = tuple(getattr(verification, "observations", ()))
    by_key = {}
    for item in observations:
        kind = getattr(item, "kind", None)
        index = getattr(item, "index", None)
        if kind not in ("text", "event") or type(index) is not int or index < 0:
            raise ValueError("A verified visual observation is invalid")
        key = (kind, index)
        if key in by_key:
            raise ValueError("A verified visual observation is duplicated")
        by_key[key] = item

    lines = [
        "Half-open pixel boxes are checked against the request's original crop and exact mask set.",
        _format_verified_area(
            "Original selected crop", size=source_size,
            mask_area=verification.mask_union_area_px,
            visible_area=verification.visible_area_px,
            observation_area=verification.observation_union_area_px,
            unobserved_area=verification.unobserved_visible_area_px,
        ),
        _format_verified_area(
            "PNG sent to the provider", size=png_size,
            mask_area=verification.png_mask_union_area_px,
            visible_area=verification.png_visible_area_px,
            observation_area=verification.png_observation_union_area_px,
            unobserved_area=verification.png_unobserved_visible_area_px,
        ),
        "Observation-box area is a geometric coverage measure, not an understanding or accuracy score.",
    ]

    conflicts = tuple(getattr(verification, "conflicts", ()))
    conflict_text_indices = set()
    for conflict in conflicts:
        first = getattr(conflict, "first_text_index", None)
        second = getattr(conflict, "second_text_index", None)
        if type(first) is not int or type(second) is not int or first < 0 or second < 0:
            raise ValueError("A verified numeric conflict is invalid")
        conflict_text_indices.update((first, second))
        lines.append(
            f"Possible same-field numeric conflict between text rows {first + 1} and "
            f"{second + 1}. Compare the visible pixels manually before using this result."
        )
    threshold = getattr(verification, "evidence_threshold", None)
    threshold_text = _model_confidence_text(threshold)
    lines.append(
        f"App evidence threshold: {threshold_text} inclusive. Confidence values are model-reported."
    )
    if conflicts:
        lines.append(
            "A same-field numeric conflict blocks acceptance of the entire response, "
            "even if another observation meets the evidence threshold. Compare the visible pixels manually."
        )
    elif getattr(verification, "evidence_sufficient", None) is True:
        lines.append(
            f"At least one visible text or event observation met the app's {threshold_text} "
            "evidence threshold. This supports human review only."
        )
    else:
        lines.append(
            f"No unconflicted visible text or event observation met the app's {threshold_text} "
            "evidence threshold. Manual review is required, "
            "and a vision suggestion cannot be accepted as a training label."
        )

    for index, row in enumerate(tuple(getattr(result, "text", ()) or ())):
        item = by_key.get(("text", index))
        if item is None:
            raise ValueError("A text observation has no verified pixel box")
        state = "located evidence" if item.adoptable else "manual review; not training evidence"
        if index in conflict_text_indices:
            state = "numeric conflict; manual review required"
        value = getattr(row, "value", None)
        value_text = ""
        if value is not None:
            value_text = f"; value {_safe_visual_value(value)}"
        lines.append(
            f"Text row {index + 1}: source pixels {item.source_box}; sent-PNG pixels "
            f"{item.png_box}; model-reported confidence {_model_confidence_text(item.confidence)}; "
            f"{state}{value_text}."
        )
    for index, row in enumerate(tuple(getattr(result, "events", ()) or ())):
        item = by_key.get(("event", index))
        if item is None:
            raise ValueError("A UI event has no verified pixel box")
        state = "located evidence" if item.adoptable else "manual review; not training evidence"
        lines.append(
            f"Event {index + 1} ({_safe_visual_display_text(row.name)}): source pixels "
            f"{item.source_box}; sent-PNG pixels {item.png_box}; model-reported confidence "
            f"{_model_confidence_text(item.confidence)}; {state}."
        )

    if frame_change_summary is not None:
        if not getattr(frame_change_summary, "baseline_available", False):
            lines.append(
                "No prior masked-frame baseline is available. Changes between frames are unknown."
            )
        else:
            regions = tuple(getattr(frame_change_summary, "regions", ()))
            conflicted = conflict_text_indices
            usable_boxes = tuple(
                item.source_box for item in observations
                if item.adoptable is True
                and not (item.kind == "text" and item.index in conflicted)
            )
            unlocated = 0
            changed_pixels = getattr(frame_change_summary, "changed_pixels", None)
            visible_pixels = getattr(frame_change_summary, "visible_pixels", None)
            percentage = _format_visible_change_percentage(changed_pixels, visible_pixels)
            if percentage is None:
                lines.append(
                    "Local masked-frame change: the exact visible-pixel percentage is unavailable "
                    "because exact pixel counts were not supplied."
                )
            else:
                lines.append(
                    f"Local masked-frame change: {percentage} of visible pixels changed "
                    f"({changed_pixels:,} of {visible_pixels:,}); mean channel difference "
                    f"{frame_change_summary.mean_intensity:.3f} (0–1)."
                )
            for region in regions:
                region_box = (region.x0, region.y0, region.x1, region.y1)
                overlaps = any(
                    region_box[0] < box[2] and box[0] < region_box[2]
                    and region_box[1] < box[3] and box[1] < region_box[3]
                    for box in usable_boxes
                )
                if not overlaps:
                    unlocated += 1
                lines.append(
                    f"Changed grid cell pixels {region_box}: "
                    + ("a qualifying observation box overlaps this cell; the change's meaning is not confirmed."
                       if overlaps else "no qualifying observation box overlaps this cell; manual confirmation is pending.")
                )
            if unlocated:
                lines.append(
                    f"{unlocated} changed grid cell(s) have no qualifying observation-box overlap. "
                    "No event order or action is inferred from these changes."
                )
            else:
                lines.append(
                    "Grid-cell overlap does not establish what changed. No event order or action is inferred."
                )
    return "\n".join(lines)


def format_screen_review_item(item):
    """Format a conservative review status without exposing unsupported labels."""
    status = getattr(item, "review_status", None)
    if status == "supported":
        return "Supported", getattr(item, "confirmed_label", "")
    if status == "blocked":
        return "Blocked by mask", ""
    if status == "manual_review" and getattr(item, "review_reason", None) == "small_color_detail":
        return "Manual review · small color detail", ""
    if status == "manual_review":
        return "Manual review required", ""
    if status == "conflict":
        return "Conflict · manual review", ""
    return "Unknown · no label", ""


def format_screen_review_comparison(item, appearance_changed):
    """Keep supported label changes separate from local appearance changes."""
    changed = getattr(item, "changed", None)
    label = ("Different label" if changed is True else
             "Same label" if changed is False else "Not comparable")
    appearance = (
        "The selected region has different visible pixels." if appearance_changed is True else
        "The selected region has the same visible pixels." if appearance_changed is False else
        "The selected region's appearance cannot be compared."
    )
    return label, appearance


def format_screen_review_label_history(history):
    """Format the two explicit reviews without treating unknown labels as matches."""
    if history is None:
        return ()
    lines = [
        f"Label comparison in capture order. Frame {history.previous_frame_id} at "
        f"{history.previous_captured_at_ms} ms, then frame {history.current_frame_id} at "
        f"{history.current_captured_at_ms} ms."
    ]
    status_text = {
        "unknown": "unknown",
        "conflict": "conflicting",
        "manual_review": "manual review required",
        "blocked": "blocked by mask",
    }
    for pair in history.pairs:
        previous = (pair.previous_label if pair.previous_label is not None else
                    status_text.get(pair.previous_status, "unconfirmed"))
        current = (pair.current_label if pair.current_label is not None else
                   status_text.get(pair.current_status, "unconfirmed"))
        result = ("Different label" if pair.changed is True else
                  "Same label" if pair.changed is False else "Not comparable")
        lines.append(f"Project {pair.slot}. Earlier {previous}. Later {current}. {result}.")
    return tuple(lines)


def validate_screen_review_appearance(changes, snapshot, comparison_available):
    """Require one local appearance result per reviewed slot."""
    if not isinstance(changes, tuple) or len(changes) != len(snapshot.items):
        raise ValueError("The local appearance comparison is incomplete")
    for change, item in zip(changes, snapshot.items, strict=True):
        if (not isinstance(change, tuple) or len(change) != 2
                or type(change[0]) is not int or change[0] != item.slot
                or (change[1] is not None and type(change[1]) is not bool)
                or (change[1] is not None and
                    (not comparison_available or item.review_status == "blocked"))):
            raise ValueError("The local appearance comparison does not match the review")


def validate_screen_review_shift(shift, snapshot, comparison_available, status=None):
    """Accept only a bounded local shift for one comparable, unmasked selection."""
    if status not in (None, "needs_second", "blocked", "too_small", "unavailable", "matched"):
        raise ValueError("The local patch comparison status is invalid")
    if status is not None and len(snapshot.items) != 1:
        raise ValueError("The local patch comparison requires one selection")
    if status == "blocked" and snapshot.items[0].review_status != "blocked":
        raise ValueError("The local patch exclusion does not match the review")
    if (status in ("needs_second", "too_small", "unavailable", "matched")
            and snapshot.items[0].review_status == "blocked"):
        raise ValueError("The local patch comparison requires an unmasked region")
    if (status == "matched" and shift is None
            or status != "matched" and shift is not None):
        raise ValueError("The local patch comparison status does not match the shift")
    if shift is None:
        return
    if (not comparison_available or len(snapshot.items) != 1
            or snapshot.items[0].review_status == "blocked"
            or type(shift) is not tuple or len(shift) != 2
            or any(type(value) is not int or not -8 <= value <= 8 for value in shift)):
        raise ValueError("The local patch shift does not match the review")


def _screen_review_model_revision(model):
    """Identify the fitted model and its immutable example rows without copying them."""
    if model is None:
        return None
    examples = getattr(model, "examples", ())
    if not isinstance(examples, (tuple, list)) or len(examples) > 512:
        raise ValueError("A visual project model has an invalid example revision")
    return id(model), tuple(id(example) for example in examples)


def screen_review_catalog_signature(rows):
    """Build a bounded identity signature for the current ordered project catalog."""
    signature = []
    for slot, name, project, model, examples, anchor in tuple(rows):
        signature.append((
            slot, name, id(project), _screen_review_model_revision(model),
            tuple(id(example) for example in examples), tuple(anchor),
        ))
    return tuple(signature)


def make_screen_review_context(source_generation, frame_id, captured_at_ms,
                               scope_revision, frame, masks, selections):
    """Build a bounded freshness token without copying or retaining image pixels."""
    if (type(source_generation) is not int or source_generation < 0
            or type(frame_id) is not int or frame_id < 1
            or type(captured_at_ms) is not int or captured_at_ms < 0
            or type(scope_revision) is not int or scope_revision < 0):
        raise ValueError("The authorized frame token is invalid")
    size = getattr(frame, "size", None)
    if (not isinstance(size, (tuple, list)) or len(size) != 2
            or any(type(value) is not int for value in size)
            or not (1 <= size[0] <= 8192 and 1 <= size[1] <= 8192)
            or size[0] * size[1] > 16_000_000):
        raise ValueError("The authorized frame dimensions are invalid")
    if not isinstance(masks, (tuple, list)) or len(masks) > 64:
        raise ValueError("The authorized frame mask list is invalid")
    checked_masks = []
    for area in masks:
        if (not isinstance(area, (tuple, list)) or len(area) != 4
                or any(type(value) is not int for value in area)
                or area[0] < 0 or area[1] < 0
                or area[0] >= area[2] or area[1] >= area[3]
                or area[2] > size[0] or area[3] > size[1]):
            raise ValueError("The authorized frame mask bounds are invalid")
        checked_masks.append(tuple(area))
    if not isinstance(selections, (tuple, list)) or not 1 <= len(selections) <= 8:
        raise ValueError("Select between one and eight trained visual projects")
    checked_projects = []
    seen_slots = set()
    for selection_item in selections:
        slot = getattr(selection_item, "slot", None)
        pixels = getattr(selection_item, "pixel_region", None)
        normalized = getattr(selection_item, "normalized_region", None)
        model = getattr(selection_item, "model", None)
        if type(slot) is not int or slot < 1 or slot in seen_slots or model is None:
            raise ValueError("A selected visual project is invalid")
        if (not isinstance(pixels, (tuple, list)) or len(pixels) != 4
                or any(type(value) is not int for value in pixels)
                or pixels[0] < 0 or pixels[1] < 0
                or pixels[0] >= pixels[2] or pixels[1] >= pixels[3]
                or pixels[2] > size[0] or pixels[3] > size[1]):
            raise ValueError("A selected visual project region is invalid")
        if (not isinstance(normalized, (tuple, list)) or len(normalized) != 4
                or any(type(value) not in (int, float) or not isfinite(value) for value in normalized)):
            raise ValueError("A selected visual project anchor is invalid")
        seen_slots.add(slot)
        checked_projects.append((
            slot, tuple(pixels), tuple(normalized), _screen_review_model_revision(model),
        ))
    return ScreenReviewContext(
        source_generation, frame_id, captured_at_ms, scope_revision, id(frame),
        tuple(size), tuple(sorted(checked_masks)), tuple(sorted(checked_projects)),
    )


def screen_review_context_is_current(expected, current):
    """Require the exact source, frame, range, masks and project revisions."""
    return isinstance(expected, ScreenReviewContext) and expected == current


def screen_review_contexts_share_scope(previous, current):
    """Check the source generation, selection, models and masks without comparing time."""
    if not isinstance(previous, ScreenReviewContext) or not isinstance(current, ScreenReviewContext):
        return False
    stable_previous = (
        previous.source_generation, previous.scope_revision, previous.frame_size,
        previous.masks, previous.projects,
    )
    stable_current = (
        current.source_generation, current.scope_revision, current.frame_size,
        current.masks, current.projects,
    )
    return stable_previous == stable_current


def screen_review_contexts_are_comparable(previous, current):
    """Allow only a later real capture within an unchanged authorized review scope."""
    return screen_review_contexts_share_scope(previous, current) and (
        current.frame_id > previous.frame_id
        and current.captured_at_ms > previous.captured_at_ms
    )


def analyze_authorized_frame_checked(analyze, frame, masks, selections, context,
                                     current_context, is_authorized):
    """Run one local review only while its exact retained frame remains authorized."""
    if is_authorized() is not True or not screen_review_context_is_current(context, current_context()):
        raise PermissionError("The authorized frame changed before review")
    result = analyze(
        frame, masks, selections,
        source_generation=context.source_generation,
        frame_id=context.frame_id,
        captured_at_ms=context.captured_at_ms,
    )
    if is_authorized() is not True or not screen_review_context_is_current(context, current_context()):
        raise PermissionError("The authorized frame changed during review")
    return result


def compare_authorized_frames_checked(compare, previous, current,
                                      previous_context, current_context,
                                      live_context, is_authorized):
    """Compare two explicit results only while the current frame is still authorized."""
    if (is_authorized() is not True
            or not screen_review_context_is_current(current_context, live_context())
            or not screen_review_contexts_are_comparable(previous_context, current_context)):
        raise PermissionError("The reviewed frames no longer share a current authorized scope")
    result = compare(previous, current)
    if is_authorized() is not True or not screen_review_context_is_current(current_context, live_context()):
        raise PermissionError("The authorized frame changed during comparison")
    return result


def validate_screen_review_snapshot(snapshot, context):
    """Reject malformed review metadata before any labels or areas reach the UI."""
    if not isinstance(context, ScreenReviewContext):
        raise ValueError("The screen review context is invalid")
    for name, expected in (
        ("source_generation", context.source_generation),
        ("frame_id", context.frame_id),
        ("captured_at_ms", context.captured_at_ms),
        ("frame_size", context.frame_size),
        ("masks", context.masks),
    ):
        if getattr(snapshot, name, None) != expected:
            raise ValueError("The screen review result does not match the confirmed frame")
    width, height = context.frame_size
    counts = {}
    for name in ("total_pixels", "masked_pixels", "visible_pixels", "reviewed_pixels",
                 "supported_pixels", "unreviewed_pixels"):
        value = getattr(snapshot, name, None)
        if type(value) is not int or value < 0:
            raise ValueError("The screen review area summary is invalid")
        counts[name] = value
    masks = context.masks
    regions = tuple(row[1] for row in context.projects)
    blocked_regions = tuple(
        region for region in regions
        if any(
            max(region[0], mask[0]) < min(region[2], mask[2])
            and max(region[1], mask[1]) < min(region[3], mask[3])
            for mask in masks
        )
    )
    reviewed_regions = tuple(region for region in regions if region not in blocked_regions)
    supported_regions = tuple(
        getattr(item, "pixel_region", None) for item in getattr(snapshot, "items", ())
        if getattr(item, "review_status", None) == "supported"
    )
    expected_masked = _pixel_union_area(masks)
    expected_reviewed = _pixel_union_area(reviewed_regions)
    expected_supported = _pixel_union_area(supported_regions)
    if (counts["total_pixels"] != width * height
            or counts["masked_pixels"] != expected_masked
            or counts["visible_pixels"] != counts["total_pixels"] - expected_masked
            or counts["reviewed_pixels"] != expected_reviewed
            or counts["supported_pixels"] != expected_supported
            or counts["unreviewed_pixels"] != counts["visible_pixels"] - expected_reviewed):
        raise ValueError("The screen review pixel totals are inconsistent")
    expected_projects = context.projects
    items = getattr(snapshot, "items", None)
    if not isinstance(items, (tuple, list)) or len(items) != len(expected_projects):
        raise ValueError("The screen review result does not match the selected projects")
    allowed_statuses = {"supported", "unknown", "conflict", "manual_review", "blocked"}
    for item, (slot, pixels, normalized, _model_revision) in zip(items, expected_projects):
        if (getattr(item, "slot", None) != slot
                or getattr(item, "pixel_region", None) != pixels
                or getattr(item, "normalized_region", None) != normalized
                or getattr(item, "review_status", None) not in allowed_statuses):
            raise ValueError("The screen review item is inconsistent with the confirmed region")
        label_id = getattr(item, "label_id", None)
        label = getattr(item, "confirmed_label", None)
        if item.review_status == "supported":
            if type(label_id) is not int or label_id < 1 or type(label) is not str or not label:
                raise ValueError("A supported screen review item has no confirmed label")
        elif label_id is not None or label is not None:
            raise ValueError("Unsupported screen review items must not expose labels")
        support_count = getattr(item, "support_count", None)
        if type(support_count) is not int or support_count < 0:
            raise ValueError("A screen review support count is invalid")
        distance = getattr(item, "distance", None)
        if distance is not None and (
                type(distance) not in (int, float) or not isfinite(distance) or distance < 0):
            raise ValueError("A screen review distance is invalid")
        changed = getattr(item, "changed", None)
        if changed is not None and type(changed) is not bool:
            raise ValueError("A screen review change marker is invalid")
    if tuple(getattr(item, "slot", None) for item in items) != tuple(row[0] for row in expected_projects):
        raise ValueError("Screen review items must be sorted by project slot")
    return None


def fixed_crop(frame, origin):
    """Crop exactly one Signal Catch canvas without expanding the request."""
    if getattr(frame, "size", None) is None:
        raise ValueError("No retained preview")
    if (not isinstance(origin, (tuple, list)) or len(origin) != 2
            or any(type(value) is not int for value in origin)):
        raise ValueError("Choose an integer crop origin")
    x, y = origin
    width, height = frame.size
    crop_width, crop_height = ANALYSIS_SIZE
    if x < 0 or y < 0 or x + crop_width > width or y + crop_height > height:
        raise ValueError("The full 480x300 crop must fit inside the retained preview")
    return frame.crop((x, y, x + crop_width, y + crop_height))


def apply_exclusion_masks(frame, masks):
    """Return a copied frame with every selected exclusion rectangle blacked out."""
    from PIL import Image, ImageDraw

    if not isinstance(frame, Image.Image):
        raise ValueError("A retained local image is required")
    width, height = frame.size
    if (width <= 0 or height <= 0 or width > 8192 or height > 8192
            or width * height > 16_000_000):
        raise ValueError("The selected image exceeds safe dimensions")
    if not isinstance(masks, (tuple, list)) or len(masks) > 64:
        raise ValueError("The exclusion mask list is invalid")
    validated = []
    for rect in masks:
        if (not isinstance(rect, (tuple, list)) or len(rect) != 4
                or any(type(value) is not int for value in rect)):
            raise ValueError("An exclusion mask has invalid bounds")
        left, top, right, bottom = rect
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("An exclusion mask is outside the selected image")
        validated.append((left, top, right, bottom))
    masked = frame.convert("RGBA" if "A" in frame.getbands() else "RGB")
    draw = ImageDraw.Draw(masked)
    for left, top, right, bottom in validated:
        fill = (0, 0, 0, 255) if masked.mode == "RGBA" else (0, 0, 0)
        draw.rectangle((left, top, right - 1, bottom - 1), fill=fill)
    return masked


def _format_visible_change_percentage(changed_pixels, visible_pixels):
    """Format a pixel-count ratio without rounding nonzero changes to zero or all pixels."""
    if (type(changed_pixels) is not int or type(visible_pixels) is not int
            or visible_pixels <= 0 or not 0 <= changed_pixels <= visible_pixels):
        return None
    if changed_pixels == 0:
        return "0%"
    if changed_pixels == visible_pixels:
        return "100%"
    ratio = changed_pixels / visible_pixels
    if ratio < 0.001:
        return "<0.1%"
    percentage = ratio * 100
    decimals = 1
    while decimals <= 9:
        text = f"{percentage:.{decimals}f}"
        if float(text) < 100:
            return text + "%"
        decimals += 1
    return "<100%"


def format_frame_change_summary(summary):
    """Format bounded local image-change statistics without storing image content."""
    if not getattr(summary, "baseline_available", False):
        return (
            f"Local baseline: none for this {summary.width}×{summary.height} selected image. "
            f"{getattr(summary, 'visible_pixels', 0):,} visible pixels are eligible; "
            "changes are unknown until two distinct authorized frames are compared."
        )
    changed_pixels = getattr(summary, "changed_pixels", None)
    visible_pixels = getattr(summary, "visible_pixels", None)
    threshold = getattr(summary, "threshold", None)
    if (type(changed_pixels) is not int or type(visible_pixels) is not int
            or visible_pixels <= 0 or not 0 <= changed_pixels <= visible_pixels
            or type(threshold) is not int or not 0 <= threshold <= 254
            or type(summary.changed_ratio) not in (int, float)
            or not isfinite(summary.changed_ratio)
            or abs(summary.changed_ratio - changed_pixels / visible_pixels) > 1e-12):
        raise ValueError("The local frame-change counts are inconsistent")
    percentage = _format_visible_change_percentage(changed_pixels, visible_pixels)
    if percentage is None:
        raise ValueError("The local frame-change counts are inconsistent")
    if changed_pixels == 0:
        headline = (
            f"0 of {visible_pixels:,} visible pixels changed above channel threshold {threshold}; "
            "this does not prove the frames were identical."
        )
    elif percentage == "<0.1%":
        headline = (
            f"Less than 0.1% of visible pixels changed above channel threshold {threshold} "
            f"({changed_pixels:,} of {visible_pixels:,})."
        )
    else:
        headline = (
            f"{percentage} of visible pixels changed above channel threshold "
            f"{threshold} ({changed_pixels:,} of {visible_pixels:,})."
        )
    lines = [
        headline,
        f"Mean channel difference across visible pixels: {summary.mean_intensity:.3f} (0–1).",
        f"Excluded by mask union: {getattr(summary, 'masked_pixels', 0):,} pixels.",
    ]
    for region in sorted(summary.regions, key=lambda item: (-item.changed_ratio, item.row, item.column))[:8]:
        region_percentage = _format_visible_change_percentage(
            getattr(region, "changed_pixels", None),
            getattr(region, "visible_pixels", None),
        )
        if region_percentage is None:
            raise ValueError("The local region-change counts are inconsistent")
        lines.append(
            f"Region row {region.row + 1}, column {region.column + 1} "
            f"pixels ({region.x0},{region.y0})–({region.x1},{region.y1}): "
            f"{region.changed_pixels:,} of {region.visible_pixels:,} visible pixels changed "
            f"({region_percentage}); mean difference {region.mean_intensity:.3f}."
        )
    if len(summary.regions) > 8:
        lines.append(f"{len(summary.regions) - 8} additional changed region(s) omitted from this summary.")
    return "\n".join(lines)


def _validate_local_frame_pair_order(
    previous_frame_id, current_frame_id,
    previous_captured_at_ms, current_captured_at_ms,
):
    if (type(previous_frame_id) is not int or previous_frame_id <= 0
            or type(current_frame_id) is not int or current_frame_id <= previous_frame_id
            or type(previous_captured_at_ms) is not int or previous_captured_at_ms < 0
            or type(current_captured_at_ms) is not int
            or current_captured_at_ms <= previous_captured_at_ms):
        raise ValueError("The local frame pair is not strictly ordered")
    return current_captured_at_ms - previous_captured_at_ms


@dataclass(frozen=True, slots=True)
class _BarMeasurementFrameToken:
    """Bind a temporary bar sample to one retained image without retaining it."""

    scope_key: tuple
    frame_id: int
    captured_at_ms: int
    image_size: tuple[int, int]
    image_identity: int


def _bar_measurement_frame_token(scope_key, frame_id, captured_at_ms, image):
    size = getattr(image, "size", None)
    if (type(scope_key) is not tuple
            or type(frame_id) is not int or frame_id <= 0
            or type(captured_at_ms) is not int or captured_at_ms < 0
            or type(size) is not tuple or len(size) != 2
            or any(type(value) is not int or value <= 0 for value in size)):
        raise ValueError("The authorized bar-measurement frame is invalid")
    return _BarMeasurementFrameToken(
        scope_key, frame_id, captured_at_ms, size, id(image),
    )


def _bar_measurement_source_fingerprint(scope_key):
    if type(scope_key) is not tuple:
        raise ValueError("The authorized bar-measurement scope is invalid")
    # The app's numeric generation changes on a new authorization and contains no window data.
    if scope_key and type(scope_key[0]) is int and scope_key[0] >= 0:
        return scope_key[0]
    return hashlib.sha256(repr(scope_key).encode("utf-8")).digest()


def _bar_measurement_record_is_valid(value):
    if value is None:
        return False
    axis_length = getattr(value, "axis_length", None)
    filled_pixels = getattr(value, "filled_pixels", None)
    ratio = getattr(value, "ratio", None)
    clear_ratio = getattr(value, "clear_pixel_ratio", None)
    line_ratio = getattr(value, "consistent_line_ratio", None)
    spread = getattr(value, "boundary_spread_pixels", None)
    ambiguous = getattr(value, "ambiguous_pixels", None)
    if (type(axis_length) is not int or axis_length <= 0
            or type(filled_pixels) is not int or not 0 <= filled_pixels <= axis_length
            or type(ratio) not in (int, float) or not isfinite(ratio)
            or not 0 <= ratio <= 1
            or abs(ratio - (filled_pixels / axis_length)) > 1e-12
            or type(clear_ratio) not in (int, float) or not isfinite(clear_ratio)
            or not 0 <= clear_ratio <= 1
            or type(line_ratio) not in (int, float) or not isfinite(line_ratio)
            or not 0 <= line_ratio <= 1
            or type(spread) is not int or spread < 0
            or type(ambiguous) is not int or ambiguous < 0):
        return False
    return True


def _bar_geometry_record_is_valid(value):
    region = getattr(value, "region", None)
    direction = getattr(value, "direction", None)
    axis_length = getattr(value, "axis_length", None)
    short_length = getattr(value, "short_length", None)
    if (type(region) is not tuple or len(region) != 4
            or any(type(coordinate) is not int for coordinate in region)
            or type(direction) is not str
            or direction not in {
                "left_to_right", "right_to_left",
                "top_to_bottom", "bottom_to_top",
            }
            or type(axis_length) is not int or not 24 <= axis_length <= 2048
            or type(short_length) is not int or not 4 <= short_length <= 128
            or axis_length < short_length * 3
            or axis_length * short_length > 65_536):
        return False
    x0, y0, x1, y1 = region
    horizontal = direction in ("left_to_right", "right_to_left")
    expected_axis = x1 - x0 if horizontal else y1 - y0
    expected_short = y1 - y0 if horizontal else x1 - x0
    if (x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0
            or (axis_length, short_length) != (expected_axis, expected_short)):
        return False
    for color_name in ("fill_rgb", "background_rgb"):
        color = getattr(value, color_name, None)
        if (type(color) is not tuple or len(color) != 3
                or any(type(channel) is not int or not 0 <= channel <= 255
                       for channel in color)):
            return False
    return _bar_measurement_record_is_valid(getattr(value, "preview", None))


def _bar_calibration_matches_sample(sample, calibration):
    if (getattr(calibration, "roles_confirmed", None) is not True
            or not _bar_geometry_record_is_valid(sample)
            or not _bar_geometry_record_is_valid(calibration)):
        return False
    fields = (
        "protocol", "region", "direction", "axis_length", "short_length",
        "fill_rgb", "background_rgb", "preview",
    )
    protocol = getattr(sample, "protocol", None)
    return (type(protocol) is str and bool(protocol)
            and all(getattr(sample, field, None) == getattr(calibration, field, None)
                    for field in fields))


def bar_measurement_context_is_current(
    *, page, scope_mode, target_present, image_present, preview_running,
    foreground_current, source_rect, source_size, image_size, frame_id,
    captured_at_ms, expected_scope, current_scope, minimum_frame_id=0,
    selection_conflict=False,
):
    """Return whether an already retained frame is safe for explicit local review."""
    if (page != "monitor" or scope_mode != "selected_window"
            or target_present is not True or image_present is not True
            or preview_running is not False or foreground_current is not True
            or selection_conflict is not False
            or type(frame_id) is not int or frame_id <= 0
            or type(minimum_frame_id) is not int or minimum_frame_id < 0
            or frame_id <= minimum_frame_id
            or type(captured_at_ms) is not int or captured_at_ms < 0
            or type(expected_scope) is not tuple or type(current_scope) is not tuple
            or expected_scope != current_scope):
        return False
    if (type(source_rect) is not tuple or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)
            or type(source_size) is not tuple or len(source_size) != 2
            or any(type(value) is not int or value <= 0 for value in source_size)
            or type(image_size) is not tuple or len(image_size) != 2
            or any(type(value) is not int or value <= 0 for value in image_size)):
        return False
    left, top, right, bottom = source_rect
    return bool(
        0 <= left < right <= source_size[0]
        and 0 <= top < bottom <= source_size[1]
        and right - left == image_size[0]
        and bottom - top == image_size[1]
    )


def _bar_measurement_clear_frame_barrier(
    minimum_frame_id, current_frame_id, *, require_new_frame, blocked_scope,
):
    if (type(minimum_frame_id) is not int or minimum_frame_id < 0
            or (current_frame_id is not None
                and (type(current_frame_id) is not int or current_frame_id < 0))):
        raise ValueError("The bar review frame barrier is invalid")
    barrier_is_pending = (
        minimum_frame_id > 0
        and (current_frame_id is None or current_frame_id <= minimum_frame_id)
    )
    must_wait = bool(require_new_frame or blocked_scope is not None or barrier_is_pending)
    if not must_wait:
        return None
    return max(minimum_frame_id, current_frame_id or 0)


class BarMeasurementReviewState:
    """Keep only numeric bar review values, never the caller's image."""

    def __init__(self):
        self.current = None
        self.blocked_scope = None
        self.region = None
        self.direction = None
        self.sample = None
        self.sample_token = None
        self.calibration = None
        self.calibration_token = None
        self.measurement = None
        self.measurement_token = None
        self.minimum_frame_id = 0
        self._minimum_source_fingerprint = None
        self._last_source_fingerprint = None
        self._last_valid_frame_id = 0
        self._last_valid_captured_at_ms = -1
        self._last_valid_image_size = None
        self._last_valid_image_identity = None

    def _clear_values(self):
        self.current = None
        self.region = None
        self.direction = None
        self.sample = None
        self.sample_token = None
        self.calibration = None
        self.calibration_token = None
        self.measurement = None
        self.measurement_token = None

    def reset(self, *, require_frame_after=None, scope_key=None):
        if (require_frame_after is not None
                and (type(require_frame_after) is not int or require_frame_after < 0)):
            raise ValueError("The bar review frame barrier is invalid")
        if scope_key is not None:
            source_fingerprint = _bar_measurement_source_fingerprint(scope_key)
            if (self._minimum_source_fingerprint is not None
                    and source_fingerprint != self._minimum_source_fingerprint):
                self.minimum_frame_id = 0
            self._minimum_source_fingerprint = source_fingerprint
        if require_frame_after is not None:
            self.minimum_frame_id = max(self.minimum_frame_id, require_frame_after)
        self._clear_values()
        self.blocked_scope = None

    def prepare_sampling(self):
        """Invalidate prior endpoint roles before every new sampling attempt."""
        self.sample = None
        self.sample_token = None
        self.calibration = None
        self.calibration_token = None
        self.measurement = None
        self.measurement_token = None

    def clear_sample_and_calibration(self):
        self.prepare_sampling()

    def _block_current_scope(self):
        blocked = (
            _bar_measurement_source_fingerprint(self.current.scope_key)
            if self.current is not None else self.blocked_scope
        )
        if (self._last_source_fingerprint is not None
                and self._last_valid_frame_id > 0):
            self._minimum_source_fingerprint = self._last_source_fingerprint
            self.minimum_frame_id = max(
                self.minimum_frame_id, self._last_valid_frame_id,
            )
        self._clear_values()
        self.blocked_scope = blocked

    def _remember_frame_order(self, token, source_fingerprint):
        self._last_source_fingerprint = source_fingerprint
        self._last_valid_frame_id = token.frame_id
        self._last_valid_captured_at_ms = token.captured_at_ms
        self._last_valid_image_size = token.image_size
        self._last_valid_image_identity = token.image_identity

    def bind_frame(self, scope_key, frame_id, captured_at_ms, image):
        try:
            token = _bar_measurement_frame_token(
                scope_key, frame_id, captured_at_ms, image,
            )
        except (TypeError, ValueError):
            self._block_current_scope()
            return "invalid"

        source_fingerprint = _bar_measurement_source_fingerprint(token.scope_key)
        same_source_authorization = (
            self._last_source_fingerprint == source_fingerprint
        )
        if not same_source_authorization:
            self._last_source_fingerprint = source_fingerprint
            self._last_valid_frame_id = 0
            self._last_valid_captured_at_ms = -1
            self._last_valid_image_size = None
            self._last_valid_image_identity = None
        if (self._minimum_source_fingerprint is not None
                and self._minimum_source_fingerprint != source_fingerprint):
            self.minimum_frame_id = 0
        elif (self._minimum_source_fingerprint is None
                and not same_source_authorization):
            self.minimum_frame_id = 0
        self._minimum_source_fingerprint = source_fingerprint

        if self.blocked_scope is not None:
            if source_fingerprint == self.blocked_scope:
                return "blocked"
            self.reset()

        if self._last_valid_frame_id > 0:
            exact_last_frame = (
                token.frame_id == self._last_valid_frame_id
                and token.captured_at_ms == self._last_valid_captured_at_ms
            )
            if exact_last_frame:
                if (token.image_size != self._last_valid_image_size
                        or token.image_identity != self._last_valid_image_identity):
                    self._block_current_scope()
                    return "invalid"
            elif (token.frame_id <= self._last_valid_frame_id
                    or token.captured_at_ms <= self._last_valid_captured_at_ms):
                self._block_current_scope()
                return "invalid"

        previous = self.current
        if previous is None:
            if token.frame_id <= self.minimum_frame_id:
                return "await_new_frame"
            had_prior_valid_frame = (
                same_source_authorization
                and token.frame_id > self._last_valid_frame_id > 0
            )
            self.current = token
            self._remember_frame_order(token, source_fingerprint)
            return "new_frame" if had_prior_valid_frame else "ready"
        if (token.scope_key != previous.scope_key
                or token.image_size != previous.image_size):
            if same_source_authorization:
                self.minimum_frame_id = max(self.minimum_frame_id, previous.frame_id)
            self._clear_values()
            self.current = token
            self._remember_frame_order(token, source_fingerprint)
            return "scope_changed"
        if (token.frame_id == previous.frame_id
                and token.captured_at_ms == previous.captured_at_ms):
            if token.image_identity != previous.image_identity:
                self._block_current_scope()
                return "invalid"
            self._remember_frame_order(token, source_fingerprint)
            return "await_new_frame" if token.frame_id <= self.minimum_frame_id else "same"
        if (token.frame_id <= previous.frame_id
                or token.captured_at_ms <= previous.captured_at_ms):
            self._block_current_scope()
            return "invalid"

        self.sample = None
        self.sample_token = None
        self.measurement = None
        self.measurement_token = None
        if (self.calibration_token is None
                or self.calibration_token.scope_key != token.scope_key
                or self.calibration_token.image_size != token.image_size):
            self.region = None
            self.direction = None
            self.calibration = None
            self.calibration_token = None
        self.current = token
        self._remember_frame_order(token, source_fingerprint)
        return "await_new_frame" if token.frame_id <= self.minimum_frame_id else "new_frame"

    def set_region(self, region, direction):
        if (self.current is None or self.current.frame_id <= self.minimum_frame_id
                or type(region) is not tuple or len(region) != 4
                or any(type(value) is not int for value in region)
                or type(direction) is not str
                or direction not in {
                    "left_to_right", "right_to_left",
                    "top_to_bottom", "bottom_to_top",
                }):
            raise ValueError("Choose a valid bar rectangle and direction")
        x0, y0, x1, y1 = region
        width, height = self.current.image_size
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError("The bar rectangle must stay inside the retained frame")
        self.region = region
        self.direction = direction
        self.sample = None
        self.sample_token = None
        self.calibration = None
        self.calibration_token = None
        self.measurement = None
        self.measurement_token = None

    def accept_sample(self, sample, token):
        horizontal = self.direction in ("left_to_right", "right_to_left")
        expected_axis = (
            self.region[2] - self.region[0] if self.region is not None and horizontal
            else self.region[3] - self.region[1] if self.region is not None
            else None
        )
        expected_short = (
            self.region[3] - self.region[1] if self.region is not None and horizontal
            else self.region[2] - self.region[0] if self.region is not None
            else None
        )
        x0, y0, x1, y1 = self.region if self.region is not None else (0, 0, 0, 0)
        if (self.current is None or token != self.current
                or token.frame_id <= self.minimum_frame_id
                or self.region is None or self.direction is None
                or getattr(sample, "region", None) != self.region
                or getattr(sample, "direction", None) != self.direction
                or getattr(sample, "axis_length", None) != expected_axis
                or getattr(sample, "short_length", None) != expected_short
                or x0 < 0 or y0 < 0
                or x1 > token.image_size[0] or y1 > token.image_size[1]
                or type(getattr(sample, "protocol", None)) is not str
                or not getattr(sample, "protocol", "")
                or not _bar_geometry_record_is_valid(sample)):
            raise ValueError("The bar sample does not match the current frame and selection")
        self.prepare_sampling()
        self.sample = sample
        self.sample_token = token

    def accept_calibration(self, calibration, sample, token, *, roles_confirmed):
        if (roles_confirmed is not True or self.current is None
                or token != self.current or token != self.sample_token
                or token.frame_id <= self.minimum_frame_id
                or sample is not self.sample
                or calibration is None
                or getattr(calibration, "region", None) != self.region
                or getattr(calibration, "direction", None) != self.direction
                or not _bar_calibration_matches_sample(sample, calibration)):
            raise ValueError("The confirmed colors no longer match this sampled frame")
        self.calibration = calibration
        self.calibration_token = _BarMeasurementFrameToken(
            token.scope_key, token.frame_id, token.captured_at_ms,
            token.image_size, 0,
        )
        self.sample = None
        self.sample_token = None
        self.measurement = None
        self.measurement_token = None

    def accept_measurement(self, measurement, token):
        calibration_token = self.calibration_token
        if (self.current is None or token != self.current
                or self.calibration is None or calibration_token is None
                or getattr(self.calibration, "roles_confirmed", None) is not True
                or token.frame_id <= self.minimum_frame_id
                or token.scope_key != calibration_token.scope_key
                or token.image_size != calibration_token.image_size
                or token.frame_id <= calibration_token.frame_id
                or token.captured_at_ms <= calibration_token.captured_at_ms
                or getattr(self.calibration, "region", None) != self.region
                or getattr(self.calibration, "direction", None) != self.direction
                or not _bar_geometry_record_is_valid(self.calibration)
                or not _bar_measurement_record_is_valid(measurement)
                or getattr(measurement, "axis_length", None)
                    != getattr(self.calibration, "axis_length", None)):
            raise ValueError("The bar result does not match a later authorized frame")
        self.measurement = measurement
        self.measurement_token = token

    def clear_current_values(self):
        self.sample = None
        self.sample_token = None
        self.measurement = None
        self.measurement_token = None


def format_bar_measurement_summary(
    calibration, measurement, *, calibration_frame_id,
    calibration_captured_at_ms, frame_id, captured_at_ms,
):
    """Format one explicit, same-scope bar reading without inferring game meaning."""
    spacing = _validate_local_frame_pair_order(
        calibration_frame_id, frame_id,
        calibration_captured_at_ms, captured_at_ms,
    )
    if (not _bar_geometry_record_is_valid(calibration)
            or getattr(calibration, "roles_confirmed", None) is not True
            or not _bar_measurement_record_is_valid(measurement)
            or measurement.axis_length != calibration.axis_length):
        raise ValueError("The bar measurement is invalid")
    difference = measurement.filled_pixels - calibration.preview.filled_pixels
    if difference > 0:
        change = f"increased by {difference} px since calibration"
    elif difference < 0:
        change = f"decreased by {abs(difference)} px since calibration"
    else:
        change = "no change in estimated fill length since calibration"
    return (
        f"Snapshot only — frame {frame_id} at +{captured_at_ms:,} ms; "
        f"calibrated on frame {calibration_frame_id} at +{calibration_captured_at_ms:,} ms "
        f"({spacing:,} ms later).\n"
        f"Estimated fill: {measurement.ratio * 100:.2f}% · "
        f"{measurement.filled_pixels} / {measurement.axis_length} px · {change}.\n"
        f"Readability cue: {measurement.clear_pixel_ratio * 100:.1f}% clear pixels; "
        f"{measurement.consistent_line_ratio * 100:.1f}% consistent scan lines; "
        f"boundary spread {measurement.boundary_spread_pixels} px; "
        f"{measurement.ambiguous_pixels} ambiguous pixels. This is not proof of correctness."
    )


def format_bar_calibration_summary(calibration, *, frame_id, captured_at_ms):
    if (type(frame_id) is not int or frame_id <= 0
            or type(captured_at_ms) is not int or captured_at_ms < 0
            or not _bar_geometry_record_is_valid(calibration)
            or getattr(calibration, "roles_confirmed", None) is not True):
        raise ValueError("The confirmed bar calibration is invalid")
    preview = calibration.preview
    return (
        f"Confirmed calibration from paused snapshot frame {frame_id} at +{captured_at_ms:,} ms. "
        f"Estimated fill at calibration: {preview.filled_pixels} / {preview.axis_length} px "
        f"({preview.ratio * 100:.2f}%)."
    )


def format_bar_refusal(code):
    """Map internal refusal codes to bounded, user-readable next steps."""
    messages = {
        "invalid_image": "Unknown — the retained image is unavailable. Re-select the window and pause on a new frame.",
        "unsupported_image_mode": "Unknown — this frame format cannot be measured. Re-select the authorized window.",
        "invalid_direction": "Unknown — choose a fill direction before sampling.",
        "invalid_region": "Unknown — draw or enter a valid inner rectangle inside the frame.",
        "region_out_of_bounds": "Unknown — keep the complete rectangle inside the retained image.",
        "invalid_masks": "Unknown — the current exclusion-mask list is invalid. Re-select the authorized scope.",
        "mask_intersection": "Unknown — the bar rectangle touches an exclusion mask. Choose a separate unmasked rectangle.",
        "axis_length_out_of_range": "Unknown — the bar axis must be 24 to 2,048 source pixels.",
        "short_dimension_out_of_range": "Unknown — the bar thickness must be 4 to 128 source pixels.",
        "aspect_ratio_below_minimum": "Unknown — choose a rectangle at least three times longer than it is thick.",
        "region_pixel_limit_exceeded": "Unknown — choose a smaller rectangle within the pixel limit.",
        "transparent_pixels": "Unknown — transparent pixels are not measured. Choose a fully opaque frame area.",
        "color_roles_not_confirmed": "Unknown — explicitly confirm which endpoint is fill and which is background.",
        "calibration_needs_two_visible_colors": "Unknown — both endpoint colors must be visible in a partially filled bar.",
        "calibration_contrast_below_minimum": "Unknown — endpoint colors have insufficient contrast. Choose a clearer bar.",
        "calibration_endpoint_not_flat": "Unknown — endpoint colors are not consistent enough. Choose a flatter rectangle.",
        "invalid_calibration": "Unknown — the color calibration is invalid. Clear it and sample the paused frame again.",
        "selected_region_changed": "Unknown — the selected rectangle changed. Re-select and calibrate it.",
        "non_monotone_or_reversed": "Unknown — the fill boundary is reversed or has multiple segments. Check direction and rectangle.",
        "transition_not_located": "Unknown — the transition could not be located. Wait for a partial fill and calibrate again.",
        "boundary_ambiguity_exceeded": "Unknown — too many uncertain pixels occur at the boundary. Choose a clearer frame.",
        "ambiguity_away_from_boundary": "Unknown — uncertain pixels occur away from one boundary. Choose a clearer rectangle.",
        "insufficient_clear_pixels": "Unknown — too few pixels match the confirmed colors. Check the bar and resample.",
        "inconsistent_scanlines": "Unknown — scan lines disagree. Check the rectangle and frame.",
        "boundary_spread_exceeded": "Unknown — the fill boundary varies too much across the bar. Choose a more consistent frame.",
        "invalid_measurement": "Unknown — the measured boundary failed validation. No value was kept.",
    }
    return messages.get(
        code,
        "Unknown — the bar could not be verified. Clear the selection and choose a new paused frame.",
    )


def _ai_reading_baseline_for_request(
    previous_image, previous_scope, current_scope,
    previous_frame_id, current_frame_id,
    previous_captured_at_ms, current_captured_at_ms,
    *, manual_reference_present=False,
):
    """Return an AI reading baseline only for the same scope and a strictly newer frame."""
    if (manual_reference_present is not False or previous_image is None
            or previous_scope != current_scope):
        return None
    try:
        _validate_local_frame_pair_order(
            previous_frame_id, current_frame_id,
            previous_captured_at_ms, current_captured_at_ms,
        )
    except (TypeError, ValueError):
        return None
    return previous_image


def _ai_reading_baseline_update_is_current(
    request_scope, current_scope, request_frame_id, current_frame_id,
    request_captured_at_ms, current_captured_at_ms,
    request_revision, current_revision,
    *, request_had_manual_reference, manual_reference_present,
):
    """Allow one AI baseline update only while its confirmed source state still owns it."""
    return bool(
        request_scope == current_scope
        and type(request_frame_id) is int and request_frame_id > 0
        and type(current_frame_id) is int and current_frame_id == request_frame_id
        and type(request_captured_at_ms) is int and request_captured_at_ms >= 0
        and type(current_captured_at_ms) is int
        and current_captured_at_ms == request_captured_at_ms
        and type(request_revision) is int and request_revision >= 0
        and type(current_revision) is int and current_revision == request_revision
        and request_had_manual_reference is False
        and manual_reference_present is False
    )


def format_local_frame_comparison(
    summary, *, previous_frame_id, current_frame_id,
    previous_captured_at_ms, current_captured_at_ms,
):
    """Format one explicit local frame pair with its authorized capture times."""
    spacing = _validate_local_frame_pair_order(
        previous_frame_id, current_frame_id,
        previous_captured_at_ms, current_captured_at_ms,
    )
    if getattr(summary, "baseline_available", None) is not True:
        raise ValueError("Two distinct captured frames are required for comparison")
    lines = format_frame_change_summary(summary).splitlines()
    return "\n".join((
        lines[0],
        f"Local-only pair: frame {previous_frame_id} at +{previous_captured_at_ms:,} ms "
        f"to frame {current_frame_id} at +{current_captured_at_ms:,} ms "
        f"({spacing:,} ms apart; relative to this authorization).",
        "Only these two explicitly captured frames were compared on this device; "
        "masked pixels were excluded and no event order or action is inferred.",
        *lines[1:],
    ))


def format_package_preview(plan, *, maximum_rows=3):
    """Build a bounded, human-readable preview from the exact local package plan."""
    if type(maximum_rows) is not int or not 1 <= maximum_rows <= 5:
        raise ValueError("The preview row limit must be from one through five")
    try:
        manifest = plan.manifest
        review_manifest = manifest if manifest.get("version") == 8 else None
        if review_manifest is not None:
            manifest = review_manifest["base_manifest"]
        entries = {entry.name: entry for entry in plan.entries}
        sample_entry = entries["samples.json"]
        payload = json.loads(sample_entry.content_preview)
        rows = payload.get("rows") if isinstance(payload, dict) else payload
        provenance = manifest["provenance"]
        evaluation = manifest["evaluation"]
    except (AttributeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise ValueError("The package preview is incomplete") from error
    if (type(plan.size_bytes) is not int or type(plan.sha256) is not str
            or not isinstance(rows, list) or type(manifest.get("count")) is not int):
        raise ValueError("The package preview is invalid")
    lines = [
        "Review the exact local ZIP snapshot below. Nothing is saved until you confirm.",
        f"Archive: {plan.size_bytes:,} bytes · SHA-256 {plan.sha256}",
    ]
    if review_manifest is not None:
        lines.append(f"Format v8 preserves the numeric project from v{manifest['version']}.")
        review_rows = review_manifest["review_rows"]
        lines.append(
            "Round status and AI mode will be included. "
            f"{sum(row[0] is True for row in review_rows)} completed, "
            f"{sum(row[0] is False for row in review_rows)} interrupted, "
            f"{sum(row[0] is None for row in review_rows)} not recorded. "
            f"AI modes include {sum(row[1] == 'local' for row in review_rows)} local, "
            f"{sum(row[1] == 'cloud' for row in review_rows)} cloud and "
            f"{sum(row[1] == 'unknown' for row in review_rows)} not recorded. "
            "Older app versions cannot read v8."
        )
    for name in ("manifest.json", "samples.json"):
        entry = entries.get(name)
        if entry is None:
            raise ValueError("The package preview is missing a required entry")
        lines.append(f"{name}: {entry.size_bytes:,} bytes · SHA-256 {entry.sha256}")
    lines.extend((
        f"Format: v{manifest.get('version')} · algorithm {manifest.get('algorithm')} · "
        f"{manifest['count']} demonstration row(s)",
        "Fields: elapsed_seconds, dx, dy, action. The package contains numeric demonstrations and "
        "local model data; it contains no screenshots, API keys, device identifiers, or operation log.",
        f"Recorded source category: {provenance.get('source_category', 'unknown')}; "
        f"export consent scope: {provenance.get('consent_scope', 'unknown')}.",
    ))
    if manifest.get("version") == 5:
        temporal = manifest.get("temporal", {})
        counts = manifest.get("sample_counts", {})
        if temporal.get("count", 0):
            lines.append(
                f"Opt-in temporal policy: {temporal.get('algorithm', 'unknown')} · "
                f"{temporal.get('count', 0)} sequential demonstration row(s). "
                "It is stored beside the PlayStyle model and is never selected automatically."
            )
        else:
            lines.append(
                "This v5 package preserves per-sample provenance but does not include a temporal policy."
            )
        lines.append(
            f"Examples: {counts.get('total', len(rows))} total · "
            f"{counts.get('other_sources', 0)} non-AI · "
            f"{counts.get('reviewed_ai_annotation', 0)} explicitly reviewed AI label(s)."
        )
        lines.append(
            "The chronological holdout below evaluates only the PlayStyle model; "
            "the temporal policy has not been separately evaluated in this package."
        )
    if evaluation.get("status") == "available":
        lines.append(
            ("Internal chronological PlayStyle holdout: " if manifest.get("version") == 5
             else "Internal chronological holdout: ") +
            f"{evaluation.get('train_count')} train / {evaluation.get('test_count')} test, "
            f"{evaluation.get('unknown_count')} unknown; MAE "
            f"{evaluation.get('mae_x10000', 'unreported')}/10000."
        )
    else:
        lines.append(
            ("Internal chronological PlayStyle holdout unavailable: "
             if manifest.get("version") == 5 else "Internal chronological holdout unavailable: ") +
            f"{evaluation.get('reason', 'reason not recorded')}."
        )
    lines.append(f"Sample preview (first {min(maximum_rows, len(rows))} row(s) only):")
    lines.extend(json.dumps(row, ensure_ascii=True, separators=(",", ":")) for row in rows[:maximum_rows])
    if len(rows) > maximum_rows:
        lines.append(f"{len(rows) - maximum_rows} remaining row(s) are not shown here.")
    lines.append("Inspect the selected values before sharing; ZIP exports are not encrypted.")
    return "\n".join(lines)


def format_visual_example_action(action, input_source):
    """Describe a reviewed visual action without confusing unknown with neutral."""
    if type(input_source) is not str or input_source not in (
            "keyboard", "mouse", "controller", "no_action"):
        raise ValueError("Unsupported visual teaching input source")
    if action is None:
        return "No action label" if input_source == "no_action" else f"No action label · {input_source}"
    if (isinstance(action, bool) or not isinstance(action, (int, float))
            or not isfinite(float(action)) or not -1.0 <= float(action) <= 1.0
            or input_source == "no_action"):
        raise ValueError("Invalid visual action label")
    value = float(action)
    if value == 0.0:
        return f"Explicit neutral 0.000 · {input_source}"
    direction = "Left" if value < 0 else "Right"
    return f"{direction} · strength {abs(value):.3f} · {input_source}"


def visual_project_export_snapshot(projects, selected_names):
    """Freeze the exact reviewed rows selected for one general learning export."""
    if not isinstance(projects, dict):
        raise ValueError("Visual projects are unavailable for export")
    try:
        names = tuple(selected_names)
    except TypeError as error:
        raise ValueError("Visual project selection is invalid") from error
    if (any(type(name) is not str or not name for name in names)
            or len(set(names)) != len(names)):
        raise ValueError("Visual project selection is invalid")
    snapshot = []
    for name in names:
        project = projects.get(name)
        if project is None:
            raise ValueError("A selected visual project is no longer available")
        rows = tuple(getattr(project, "examples", ()))
        if not rows:
            raise ValueError("Only reviewed visual projects with examples can be included")
        snapshot.append((name, rows))
    return tuple(snapshot)


def visual_project_export_snapshot_is_current(projects, snapshot):
    """Detect changes to selected project rows while the export preview is open."""
    try:
        if not isinstance(projects, dict):
            return False
        for name, rows in tuple(snapshot):
            project = projects.get(name)
            if project is None or tuple(getattr(project, "examples", ())) != tuple(rows):
                return False
        return True
    except (AttributeError, TypeError, ValueError):
        return False


def visual_bundle_project_groups(candidate):
    """Return validated visual datasets without merging independent v7 projects."""
    if hasattr(candidate, "visual_projects"):
        groups = tuple(tuple(rows) for rows in candidate.visual_projects)
        if (len(groups) < 2 or any(not rows for rows in groups)
                or sum(len(rows) for rows in groups) > 512):
            raise ValueError("The multi-project visual bundle has invalid project boundaries")
        return groups
    if hasattr(candidate, "visual_examples"):
        rows = tuple(candidate.visual_examples)
        return (rows,) if rows else ()
    return ()


def format_visual_bundle_preview(plan, examples=None, *, configured_secrets=()):
    """Summarize validated v6 or v7 rows without exposing feature grids."""
    import io
    import hashlib
    from zipfile import ZipFile
    from shadowplayer_worker.learning.learning_package import load_learning_project_bytes
    from shadowplayer_worker.teaching.visual_teaching_session import group_visual_examples
    try:
        data = plan.data
        manifest = plan.manifest
        outer_version = manifest.get("version")
        review_manifest = manifest if outer_version == 8 else None
        if review_manifest is not None:
            manifest = review_manifest["base_manifest"]
        entries = tuple(plan.entries)
        entry_map = {entry.name: entry for entry in entries}
        provenance = manifest["provenance"]
        counts = manifest["counts"]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError("The visual bundle preview is incomplete") from error
    version = manifest.get("version")
    if (type(data) is not bytes or type(version) is not int or version not in (6, 7)
            or type(plan.size_bytes) is not int
            or plan.size_bytes <= 0 or type(plan.sha256) is not str
            or hashlib.sha256(data).hexdigest() != plan.sha256
            or plan.size_bytes != len(data)
            or len(plan.sha256) != 64 or type(counts) is not dict
            or any(name not in entry_map for name in ("manifest.json", "samples.json"))):
        raise ValueError("The visual bundle preview does not match its exact ZIP snapshot")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            if tuple(archive.namelist()) != ("manifest.json", "samples.json"):
                raise ValueError("The package entry list changed")
            actual_entries = {
                name: archive.read(name) for name in ("manifest.json", "samples.json")
            }
        loaded = load_learning_project_bytes(data)
    except (OSError, ValueError, TypeError, RuntimeError, KeyError) as error:
        raise ValueError("The visual bundle snapshot failed package validation") from error
    project_rows = visual_bundle_project_groups(loaded)
    rows = tuple(row for project in project_rows for row in project)
    play_style = getattr(loaded, "play_style", None)
    temporal_indices = tuple(getattr(loaded, "temporal_indices", ()))
    actual_counts = {
        "play_style": play_style.sample_count if play_style is not None else 0,
        "temporal": len(temporal_indices),
        "visual": len(rows),
    }
    if version == 7:
        actual_counts["visual_projects"] = len(project_rows)
    loaded_provenance = getattr(loaded, "provenance", None)
    actual_provenance = {
        "source_category": getattr(loaded_provenance, "source_category", None),
        "consent_scope": getattr(loaded_provenance, "consent_scope", None),
    }
    expected_examples = None
    if examples is not None:
        expected_examples = tuple(examples)
        if version == 7:
            expected_examples = tuple(tuple(project) for project in expected_examples)
    actual_examples = project_rows if version == 7 else rows
    if (not rows or counts != actual_counts or provenance != actual_provenance
            or (expected_examples is not None and expected_examples != actual_examples)):
        raise ValueError("The displayed visual examples do not match the validated ZIP rows")
    if _contains_configured_secret(
            [row.confirmed_label for row in rows], configured_secrets):
        raise ValueError(
            "A reviewed visual label matches a currently configured secret; remove or relabel it before export."
        )
    lines = [
        f"Review this exact v{outer_version} local ZIP snapshot. It is not saved until you confirm.",
        f"Archive: {plan.size_bytes:,} bytes · SHA-256 {plan.sha256}",
        "Entries:",
    ]
    if review_manifest is not None:
        review_rows = review_manifest["review_rows"]
        lines.append(
            "Round status and AI mode will be included. "
            f"{sum(row[0] is True for row in review_rows)} completed, "
            f"{sum(row[0] is False for row in review_rows)} interrupted, "
            f"{sum(row[0] is None for row in review_rows)} not recorded. "
            f"AI modes include {sum(row[1] == 'local' for row in review_rows)} local, "
            f"{sum(row[1] == 'cloud' for row in review_rows)} cloud and "
            f"{sum(row[1] == 'unknown' for row in review_rows)} not recorded. "
            "Older app versions cannot read v8."
        )
    for name in ("manifest.json", "samples.json"):
        entry = entry_map[name]
        content = actual_entries[name]
        if (type(entry.size_bytes) is not int or entry.size_bytes < 0
                or type(entry.sha256) is not str or len(entry.sha256) != 64
                or entry.size_bytes != len(content)
                or entry.sha256 != hashlib.sha256(content).hexdigest()):
            raise ValueError("The visual bundle entry preview is invalid")
        lines.append(f"- {name}: {entry.size_bytes:,} bytes · SHA-256 {entry.sha256}")
    labels = sorted({row.confirmed_label for row in rows})
    actions = sorted({format_visual_example_action(row.action, row.input_source) for row in rows})
    if version == 6:
        groups = group_visual_examples(rows)
        lines.extend((
            f"Format: v6 · {actual_counts['play_style']} PlayStyle row(s) · "
            f"{actual_counts['temporal']} temporal row(s) · {len(rows)} visual example(s) · "
            f"{len(groups)} region group(s).",
            "Fields: reduced brightness and colour grids, aspect/contrast summaries, confirmed label, "
            "normalized selected-region bounds, per-segment relative milliseconds, segment, action and input source.",
            "Labels: " + ", ".join(labels[:12]) + (f"; and {len(labels) - 12} more" if len(labels) > 12 else "."),
            "Action labels: " + "; ".join(actions[:8]) + (f"; and {len(actions) - 8} more" if len(actions) > 8 else "."),
        ))
    else:
        lines.extend((
            f"Format: v7 · {actual_counts['play_style']} PlayStyle row(s) · "
            f"{actual_counts['temporal']} temporal row(s) · {len(project_rows)} independent visual project(s) · "
            f"{len(rows)} visual example(s).",
            "Each project keeps its own region, labels, actions, relative times, segments and input sources.",
            "Fields: reduced brightness and colour grids, aspect/contrast summaries, confirmed label, "
            "normalized selected-region bounds, per-segment relative milliseconds, segment, action and input source.",
        ))
        for index, project in enumerate(project_rows, 1):
            project_labels = sorted({row.confirmed_label for row in project})
            project_actions = sorted({format_visual_example_action(row.action, row.input_source) for row in project})
            source_counts = {}
            for row in project:
                source_counts[row.input_source] = source_counts.get(row.input_source, 0) + 1
            label_text = ", ".join(project_labels[:8])
            if len(project_labels) > 8:
                label_text += f", and {len(project_labels) - 8} more"
            action_text = "; ".join(project_actions[:6])
            if len(project_actions) > 6:
                action_text += f"; and {len(project_actions) - 6} more"
            source_text = ", ".join(f"{name} {count}" for name, count in sorted(source_counts.items()))
            lines.append(
                f"Visual project {index}: {len(project)} example(s) · {len(project_labels)} label(s) · "
                f"labels {label_text} · actions {action_text} · sources {source_text}."
            )
    lines.extend((
        f"Source category: {actual_provenance['source_category']} (describes PlayStyle rows only); "
        f"consent scope: {actual_provenance['consent_scope']}.",
        "The selected region's reduced numeric values and labels may reveal visible details. "
        "Original images, unselected areas, window titles, file paths, API keys and device IDs are not included. "
        "ZIPs are not encrypted and no capture, input or AI permission is restored by loading.",
        "Visual model evaluation is unavailable for this bundle; the saved rows are user-reviewed examples, not a live model result.",
    ))
    return "\n".join(lines)


def format_learning_candidate_preview(
        candidate, filename, selected_strategy, *, configured_secrets=()):
    """Describe a validated v1-v7 package before active model or scope changes."""
    name = Path(filename).name
    review_notice = ""
    review_rows = getattr(candidate, "review_provenance", None)
    if review_rows is not None:
        review_notice = (
            f"Review validated v8 from v{candidate.review_base_version}. "
            f"{sum(row[0] is True for row in review_rows)} completed, "
            f"{sum(row[0] is False for row in review_rows)} interrupted and "
            f"{sum(row[0] is None for row in review_rows)} with unknown round status. "
            f"AI modes include {sum(row[1] == 'local' for row in review_rows)} local, "
            f"{sum(row[1] == 'cloud' for row in review_rows)} cloud and "
            f"{sum(row[1] == 'unknown' for row in review_rows)} not recorded. "
            "These fields are unverified claims from the saved file.\n\n"
        )
    else:
        review_notice = "Per-row round status and AI mode were not recorded in this format.\n\n"
    if (hasattr(candidate, "visual_projects")
            and hasattr(candidate, "play_style")
            and hasattr(candidate, "temporal_policy")
            and hasattr(candidate, "provenance")):
        projects = visual_bundle_project_groups(candidate)
        if _contains_configured_secret(
                [row.confirmed_label for rows in projects for row in rows],
                configured_secrets):
            raise ValueError(
                "A loaded visual label matches a currently configured secret; the bundle was not displayed."
            )
        play_style = candidate.play_style
        temporal_rows = tuple(candidate.temporal_indices)
        algorithms = tuple(getattr(candidate.provenance, "algorithms", ()))
        project_lines = []
        for index, rows in enumerate(projects, 1):
            labels = len({row.confirmed_label for row in rows})
            project_lines.append(
                f"Visual project {index}: {len(rows)} reviewed row(s), {labels} confirmed label(s)."
            )
        return review_notice + "\n".join((
            f"Review validated {'v8 with v7 projects' if review_rows is not None else 'v7 multi-project'} learning bundle: {name}",
            f"PlayStyle: {play_style.sample_count if play_style is not None else 0} row(s).",
            f"Temporal mapping: {len(temporal_rows)} row(s); temporal policy: "
            f"{'included' if candidate.temporal_policy is not None else 'not included'}.",
            f"Visual projects: {len(projects)} independent project(s) · "
            f"{sum(len(rows) for rows in projects)} reviewed row(s).",
            *project_lines,
            "Algorithms: " + (", ".join(algorithms) if algorithms else "not recorded"),
            f"PlayStyle source category: {candidate.provenance.source_category}; "
            f"export scope: {candidate.provenance.consent_scope}.",
            f"Current selected imitation strategy remains {selected_strategy}; loading will not switch it.",
            "Loading does not restore capture, input or AI permission. Existing files are not changed.",
        ))
    if (hasattr(candidate, "play_style")
            and hasattr(candidate, "temporal_policy")
            and hasattr(candidate, "visual_examples")
            and hasattr(candidate, "provenance")):
        from shadowplayer_worker.teaching.visual_teaching_session import group_visual_examples
        play_style = candidate.play_style
        visual_rows = tuple(candidate.visual_examples)
        if _contains_configured_secret(
                [row.confirmed_label for row in visual_rows], configured_secrets):
            raise ValueError(
                "A loaded visual label matches a currently configured secret; the bundle was not displayed."
            )
        temporal_rows = tuple(candidate.temporal_indices)
        provenance = candidate.provenance
        groups = group_visual_examples(visual_rows) if visual_rows else ()
        labels = sorted({row.confirmed_label for row in visual_rows})
        algorithms = tuple(getattr(provenance, "algorithms", ()))
        return review_notice + "\n".join((
            f"Review validated {'v8 with v6 visual data' if review_rows is not None else 'v6'} learning bundle: {name}",
            f"PlayStyle: {play_style.sample_count if play_style is not None else 0} row(s).",
            f"Temporal mapping: {len(temporal_rows)} row(s); temporal policy: "
            f"{'included' if candidate.temporal_policy is not None else 'not included'}.",
            f"Visual teaching: {len(visual_rows)} reviewed example(s) across {len(groups)} region group(s).",
            "Visual labels: " + (", ".join(labels[:12]) + (" …" if len(labels) > 12 else "")
                                 if labels else "none"),
            "Algorithms: " + (", ".join(algorithms) if algorithms else "not recorded"),
            f"PlayStyle source category: {provenance.source_category}; "
            f"export scope: {provenance.consent_scope}.",
            f"Current selected imitation strategy remains {selected_strategy}; loading will not switch it.",
            "Only confirmed rows and reduced numeric features are included. The ZIP is not encrypted. "
            "Loading does not restore capture, input or AI permission.",
        ))
    version = getattr(candidate, "package_version", None)
    version_text = f"v{version}" if type(version) is int else "legacy compatible format"
    sample_count = getattr(candidate, "sample_count", None)
    if type(sample_count) is not int or sample_count < 0:
        raise ValueError("The validated learning package has no supported PlayStyle data")
    return review_notice + "\n".join((
        f"Review validated local learning package: {name} · {version_text}",
        f"PlayStyle: {sample_count} sample(s).",
        f"Current selected imitation strategy remains {selected_strategy}; loading will not switch it.",
        "Loading does not restore capture, input or AI permission. Existing files are not changed.",
    ))


def confirm_scrolled_preview(tk, ttk, parent, title, text):
    """Ask for explicit confirmation in a bounded, scrollable local preview."""
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.transient(parent)
    dialog.geometry("760x620")
    dialog.minsize(520, 360)
    dialog.columnconfigure(0, weight=1)
    dialog.rowconfigure(0, weight=1)
    body = ttk.Frame(dialog, padding=10)
    body.grid(row=0, column=0, sticky="nsew")
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=1)
    preview = tk.Text(body, wrap="word", width=88, height=30, takefocus=True)
    scrollbar = ttk.Scrollbar(body, orient="vertical", command=preview.yview)
    preview.configure(yscrollcommand=scrollbar.set)
    preview.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    preview.insert("1.0", text)
    preview.configure(state="disabled")
    answer = [False]

    def cancel():
        dialog.destroy()

    def accept():
        answer[0] = True
        dialog.destroy()

    buttons = ttk.Frame(body)
    buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    ttk.Button(buttons, text="Cancel", command=cancel).pack(side="right")
    ttk.Button(buttons, text="Confirm", command=accept).pack(side="right", padx=(0, 6))
    dialog.protocol("WM_DELETE_WINDOW", cancel)
    dialog.bind("<Escape>", lambda _event: cancel())
    dialog.grab_set()
    preview.focus_set()
    dialog.wait_window()
    return answer[0]


def preview_point(point, displayed_size, source_size):
    """Map a displayed preview click to its exact source pixel, rounding inward."""
    if (not isinstance(point, (tuple, list)) or len(point) != 2
            or any(type(value) is not int for value in point)):
        raise ValueError("Choose a preview point")
    if (len(displayed_size) != 2 or len(source_size) != 2
            or min(*displayed_size, *source_size) <= 0):
        raise ValueError("Invalid preview dimensions")
    x, y = point
    shown_width, shown_height = displayed_size
    source_width, source_height = source_size
    if not 0 <= x < shown_width or not 0 <= y < shown_height:
        raise ValueError("Choose a point inside the preview")
    # Nearest source pixel keeps common crop offsets reachable on thumbnails.
    return ((2 * x * source_width + shown_width) // (2 * shown_width),
            (2 * y * source_height + shown_height) // (2 * shown_height))


def load_local_learning_package(path):
    """Load one bounded ZIP package from a local drive; reject network paths."""
    candidate = os.fspath(path)
    if (not isinstance(candidate, str) or not candidate.strip()
            or candidate.startswith(("\\\\", "//"))
            or os.path.splitext(candidate)[1].lower() != ".zip"):
        raise ValueError("Choose a local Signal Catch ZIP package")
    if os.name == "nt":
        drive = os.path.splitdrive(os.path.abspath(candidate))[0]
        if not drive:
            raise ValueError("Choose a local drive path")
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        get_drive_type = kernel.GetDriveTypeW
        get_drive_type.argtypes = [wt.LPCWSTR]
        get_drive_type.restype = wt.UINT
        if get_drive_type(drive + "\\") == 4:  # DRIVE_REMOTE
            raise ValueError("Network locations are not supported")
    from shadowplayer_worker.learning.learning_package import load_learning_project
    return load_learning_project(candidate)


def confirmed_learning_candidate(current, candidate, confirmed):
    """Keep the current model object unless replacement was explicitly confirmed."""
    if type(confirmed) is not bool:
        raise ValueError("Replacement confirmation must be explicit")
    return candidate if confirmed else current


def accepted_label_not_added(had_frozen_model, trained):
    """Identify a failed update that preserved an existing frozen strategy."""
    if type(had_frozen_model) is not bool or type(trained) is not bool:
        raise ValueError("AI label outcome flags must be boolean")
    return had_frozen_model and not trained


def review_context_is_current(session, generation, original_inspection,
                              original_suggestion, original_observation,
                              original_frame, original_target,
                              current_inspection, current_observation,
                              current_frame, current_target):
    """Reject a review dialog result if scope or suggestion changed while it was open."""
    return (
        session.accepts_result(generation)
        and current_inspection is original_inspection
        and getattr(current_inspection, "suggestion", None) is original_suggestion
        and current_observation is original_observation
        and current_frame is original_frame
        and current_target == original_target
    )


def analyze_retained_scope(frame, api, target, source, source_rect, source_size,
                           model=None, model_source=None):
    """Analyze only a retained 480x300 crop, checking its source window twice."""
    if getattr(frame, "size", None) != ANALYSIS_SIZE:
        raise ValueError("Select an exact 480x300 crop before analysis")
    if (not isinstance(source_rect, (tuple, list)) or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)):
        raise ValueError("Invalid retained scope bounds")
    if (not isinstance(source_size, (tuple, list)) or len(source_size) != 2
            or any(type(value) is not int for value in source_size)):
        raise ValueError("Invalid source dimensions")
    left, top, right, bottom = source_rect
    if (left < 0 or top < 0 or right > source_size[0] or bottom > source_size[1]
            or (right - left, bottom - top) != ANALYSIS_SIZE):
        raise ValueError("The retained scope changed")
    if not isinstance(source, str) or not source:
        raise ValueError("Missing scope provenance")
    if target is not None and (
            api is None or not target_identity_matches(api, target, api.identify(target.handle))):
        raise ValueError("Window changed. Select it again.")
    if model is not None:
        if not getattr(model, "ready", False) or not isinstance(model_source, str) or not model_source:
            raise ValueError("The local learning package is not ready")

    from shadowplayer_worker.practice.visual_play import observe, choose_action
    dx, dy = observe(frame)
    if target is not None and not target_identity_matches(
            api, target, api.identify(target.handle)):
        raise ValueError("Window changed during analysis")
    visual_action = choose_action(dx)
    model_action = None
    model_kind = None
    model_note = None
    if model is not None:
        temporal_only = (callable(getattr(model, "observe", None))
                         and not callable(getattr(model, "predict", None)))
        if temporal_only:
            model_kind = "TemporalImitation"
            model_note = (
                "A single image cannot provide sequence history. This preview did not "
                "advance or reset the temporal model; action is unknown."
            )
        else:
            model_kind = "PlayStyle"
            predictor = getattr(model, "predict_supported", None)
            if not callable(predictor):
                predictor = model.predict
            model_action = predictor(dx, dy)
            if model_action is not None:
                if type(model_action) not in (int, float):
                    raise ValueError("The local model returned an invalid action")
                try:
                    numeric_action = float(model_action)
                except (OverflowError, ValueError) as error:
                    raise ValueError("The local model returned an invalid action") from error
                if not isfinite(numeric_action) or not -1 <= numeric_action <= 1:
                    raise ValueError("The local model returned an invalid action")
    return AnalysisResult(
        source=source,
        source_rect=tuple(source_rect),
        source_size=tuple(source_size),
        dx=dx,
        dy=dy,
        visual_action=visual_action,
        model_action=model_action,
        model_source=model_source,
        model_samples=getattr(model, "sample_count", None) if model is not None else None,
        model_kind=model_kind,
        model_note=model_note,
    )


class AnalysisSession:
    """Keep one result tied to the current retained preview generation."""

    def __init__(self):
        self._generation = 0
        self.result = None

    @property
    def generation(self):
        return self._generation

    def accepts_result(self, generation):
        """Return whether a result still belongs to the active scope generation."""
        return type(generation) is int and generation == self._generation

    def invalidate(self):
        self._generation += 1
        self.result = None

    def analyze(self, *args, **kwargs):
        self.result = None
        generation = self._generation
        result = analyze_retained_scope(*args, **kwargs)
        if generation != self._generation:
            raise ValueError("The retained scope changed during analysis")
        self.result = result
        return result


class OneShotSendGate:
    """Authorize one pending transport call; revocation never waits for network I/O."""

    def __init__(self):
        self._lock = Lock()
        self._request_token = None
        self._last_request_token = -1

    def arm(self, request_token):
        if type(request_token) is not int or request_token < 0:
            raise ValueError("Invalid AI request generation")
        with self._lock:
            if request_token <= self._last_request_token:
                raise ValueError("AI request tokens cannot be reused")
            self._last_request_token = request_token
            self._request_token = request_token

    def revoke(self, request_token=None):
        if request_token is not None and (
                type(request_token) is not int or request_token < 0):
            return False
        with self._lock:
            if request_token is None or self._request_token == request_token:
                self._request_token = None
                return True
        return False

    def authorize(self, request_token):
        if type(request_token) is not int or request_token < 0:
            return False
        with self._lock:
            if self._request_token != request_token:
                return False
            self._request_token = None
            return True


class AIRequestMailbox:
    """Keep one request's send and result slots separate from every later request."""

    def __init__(self, request_token):
        if type(request_token) is not int or request_token < 0:
            raise ValueError("Invalid AI request token")
        self.request_token = request_token
        self._results = Queue(maxsize=1)
        self._lock = Lock()
        self._worker_claimed = False
        self._result_published = False
        self._cancelled = False
        self._send_authorized = False

    def claim_worker(self):
        with self._lock:
            if self._worker_claimed or self._cancelled:
                return False
            self._worker_claimed = True
            return True

    def cancel(self):
        with self._lock:
            self._cancelled = True
            return self._send_authorized

    def authorize_send(self, authorizer):
        if not callable(authorizer):
            return False
        with self._lock:
            if (not self._worker_claimed or self._cancelled
                    or self._send_authorized):
                return False
            if authorizer() is not True:
                return False
            self._send_authorized = True
            return True

    @property
    def send_authorized(self):
        with self._lock:
            return self._send_authorized

    def publish(self, entry):
        if (type(entry) is not tuple or len(entry) != 4
                or type(entry[0]) is not int or entry[0] != self.request_token
                or (entry[2] is not None
                    and (type(entry[2]) not in (tuple, list) or len(entry[2]) != 2))
                or (entry[3] is not None and type(entry[3]) is not str)):
            return False
        with self._lock:
            if (not self._worker_claimed or self._cancelled
                    or self._result_published):
                return False
            try:
                self._results.put_nowait(entry)
            except Exception:
                return False
            self._result_published = True
            return True

    def take(self):
        return self._results.get_nowait()


class ControllerPolicyRollbackError(RuntimeError):
    """Raised when an embedded controller cannot restore its prior policy."""


def disable_inconsistent_controller(controller, reason):
    """Stop and permanently disable a controller that retains an uncommitted policy."""
    disable = getattr(controller, "_disable_policy_controller", None)
    if callable(disable):
        try:
            disable(reason)
        finally:
            try:
                controller._policy_transaction_failed = True
            except Exception:
                pass
        return
    stopper = getattr(controller, "stop", None)
    if callable(stopper):
        stopper(reason)
    try:
        controller._policy_transaction_failed = True
    except Exception:
        pass


def restore_controller_policy(controller, previous):
    """Restore and verify one controller without changing any other controller."""
    if getattr(controller, "_policy_transaction_failed", False) is True:
        raise RuntimeError("The controller was disabled after a failed policy transaction")
    if getattr(controller, "policy", None) is previous:
        getter = getattr(controller, "_get_policy", None)
        if callable(getter) and getter() is not previous:
            raise RuntimeError("The host policy was not restored")
        return True
    transactional = getattr(controller, "replace_policy_transactionally", None)
    if callable(transactional):
        restored = transactional(previous)
        if restored is not True:
            raise RuntimeError("The controller rejected policy restoration")
    else:
        setter = getattr(controller, "set_policy", None)
        if not callable(setter):
            raise RuntimeError("The embedded controller cannot restore its prior policy")
        restored = setter(previous)
        if restored is False:
            raise RuntimeError("The controller rejected policy restoration")
    if getattr(controller, "policy", None) is not previous:
        raise RuntimeError("The controller retained an uncommitted policy")
    getter = getattr(controller, "_get_policy", None)
    if callable(getter) and getter() is not previous:
        raise RuntimeError("The host retained an uncommitted policy")
    if not callable(transactional):
        refresh = getattr(controller, "refresh_policy_state", None)
        if callable(refresh) and refresh() is False:
            raise RuntimeError("The prior controller state could not be refreshed")
    return True


def restore_controller_policies_individually(snapshot):
    """Try every rollback independently and disable only controllers that fail."""
    failures = []
    for controller, previous in reversed(tuple(snapshot)):
        try:
            restore_controller_policy(controller, previous)
        except Exception as error:
            try:
                disable_inconsistent_controller(
                    controller,
                    "A policy transaction could not restore its prior state.",
                )
            except Exception:
                pass
            failures.append(error)
    return not failures


@dataclass(frozen=True)
class AIReviewCandidate:
    model: object | None
    examples: tuple
    ledger: object
    training_label_added: bool
    model_changed: bool


def prepare_ai_review_candidate(current_model, current_examples, current_ledger,
                                suggestion, observation, accepted, reason, *,
                                model_factory, ledger_factory, add_label,
                                can_append, append_example, mode, model_name,
                                provider, sample_mode=None, configured_secrets=()):
    """Build an isolated model, row list, and ledger before publishing a decision."""
    if type(accepted) is not bool or not callable(model_factory):
        raise ValueError("Invalid AI review candidate")
    examples = tuple(current_examples)
    candidate_model = (
        deepcopy(current_model) if current_model is not None else model_factory()
    )
    training_label_added = False
    model_changed = False
    if accepted:
        if (type(observation) not in (tuple, list) or len(observation) != 2
                or not callable(can_append) or not can_append(candidate_model, examples)):
            candidate_model = current_model
        else:
            had_frozen_model = bool(candidate_model.ready)
            previous_count = candidate_model.sample_count
            trained = add_label(
                candidate_model, suggestion, observation[0], observation[1],
                accepted=True,
            )
            if (accepted_label_not_added(had_frozen_model, trained)
                    or candidate_model.sample_count == previous_count):
                candidate_model = current_model
            else:
                examples = append_example(
                    examples, candidate_model.recorded_samples()[-1],
                    ai_mode=sample_mode if sample_mode in ("local", "cloud") else "unknown",
                )
                training_label_added = True
                model_changed = True
    candidate_ledger = ledger_factory()
    candidate_ledger._records = list(current_ledger.records)
    candidate_ledger.record(
        suggestion, accepted, reason, mode, model_name, provider,
        training_label_added=training_label_added,
        configured_secrets=configured_secrets,
    )
    return AIReviewCandidate(
        candidate_model, examples, candidate_ledger,
        training_label_added, model_changed,
    )


def controller_policy_matches(controller, expected):
    """Verify both the controller and its embedded host reference."""
    try:
        getter = getattr(controller, "_get_policy", None)
        return (getattr(controller, "_policy_transaction_failed", False) is not True
                and getattr(controller, "policy", None) is expected
                and (not callable(getter) or getter() is expected))
    except Exception:
        return False


def rollback_owned_controller_policies(attempted):
    """Restore only policies still owned by this transaction."""
    owned = []
    failures = False
    for controller, previous, candidate in attempted:
        current = getattr(controller, "policy", None)
        if current is previous or current is candidate:
            owned.append((controller, previous))
        elif not controller_policy_matches(controller, current):
            failures = True
            try:
                disable_inconsistent_controller(
                    controller, "The controller could not restore its policy. Reopen it before use.",
                )
            except Exception:
                pass
    return restore_controller_policies_individually(owned) and not failures


def replace_controller_policies_transactionally(updates, *, is_current=lambda: True):
    """Replace embedded policies and verify each host before returning."""
    updates = tuple(updates)
    attempted = []
    seen = set()
    try:
        for controller, candidate in updates:
            if controller is None:
                continue
            if not is_current():
                raise RuntimeError("The learning data changed during policy replacement.")
            if id(controller) in seen:
                raise ValueError("A controller may appear only once in a policy transaction")
            seen.add(id(controller))
            previous = getattr(controller, "policy")
            if not controller_policy_matches(controller, previous):
                try:
                    disable_inconsistent_controller(
                        controller, "The controller and host disagree. Reopen the controller.",
                    )
                finally:
                    raise ControllerPolicyRollbackError("A controller and its host disagree.")
            if previous is candidate:
                continue
            attempted.append((controller, previous, candidate))
            transactional = getattr(controller, "replace_policy_transactionally", None)
            if callable(transactional):
                result = transactional(candidate)
            else:
                setter = getattr(controller, "set_policy", None)
                if not callable(setter):
                    raise RuntimeError("The embedded controller cannot replace its policy")
                result = setter(candidate)
                refresh = getattr(controller, "refresh_policy_state", None)
                if result is not False and callable(refresh) and refresh() is False:
                    raise RuntimeError("The controller could not refresh its policy.")
            if result is False or not controller_policy_matches(controller, candidate):
                raise RuntimeError("An embedded controller rejected the learning policy")
            if not is_current():
                raise RuntimeError("The learning data changed during policy replacement.")
        if not all(controller_policy_matches(c, p) for c, p in updates if c is not None):
            raise RuntimeError("A controller changed during policy replacement.")
        if not is_current():
            raise RuntimeError("The learning data changed during policy replacement.")
    except Exception as error:
        if not rollback_owned_controller_policies(attempted):
            raise ControllerPolicyRollbackError(
                "A controller could not restore its prior policy. Reopen the stopped controller."
            ) from error
        raise
    return tuple((controller, previous) for controller, previous, _ in attempted)


def commit_learning_replacement(updates, *, is_current, install=None, rollback=None, publish):
    """Publish prepared learning state only after controllers and projects are ready."""
    updates = tuple(updates)
    if not is_current():
        raise RuntimeError("The learning data changed. Start the operation again.")
    previous = tuple((c, c.policy, p) for c, p in updates if c is not None)
    installed = None
    controllers_ready = False
    try:
        replace_controller_policies_transactionally(updates, is_current=is_current)
        controllers_ready = True
        if install is not None:
            installed = install()
        if (not is_current()
                or not all(controller_policy_matches(c, p) for c, _, p in previous)):
            raise RuntimeError("The learning data changed before publication.")
        publish()
    except Exception as error:
        visual_ok = True
        if installed is not None and rollback is not None:
            try:
                rollback(installed)
            except Exception:
                visual_ok = False
        controllers_ok = not controllers_ready or rollback_owned_controller_policies(previous)
        if not controllers_ok or not visual_ok:
            raise ControllerPolicyRollbackError(
                "The update could not be fully restored. Reopen the affected controller or project."
            ) from error
        raise


class TemporalPolicyAdapter:
    """Present the selected temporal model through the embedded play policy contract."""

    def __init__(self, model):
        self.model = model
        self.ready = True
        self.sample_count = len(model.to_dict()["samples"])
        self.strategy_name = "Temporal imitation"

    def observe(self, timestamp, dx, dy):
        return self.model.observe(timestamp, dx, dy)

    def reset(self):
        self.model.reset()


class UnavailableTemporalPolicy:
    """Fail closed when a temporal choice exists but no compatible model is loaded."""

    ready = False
    sample_count = 0
    strategy_name = "Temporal imitation (unavailable)"

    def observe(self, _timestamp, _dx, _dy):
        return None

    def reset(self):
        return None


def action_name(action):
    return {-1: "Left", 0: "Stay", 1: "Right"}.get(action, "No prediction")


def format_model_action(action):
    """Show discrete predictions or continuous direction and normalized strength."""
    if type(action) is int:
        return action_name(action) if action in (-1, 0, 1) else "Unknown"
    if type(action) is not float or not isfinite(action) or not -1 <= action <= 1:
        return "Unknown"
    direction = "Left" if action < 0 else "Right" if action > 0 else "Stay"
    return f"{direction} · strength {abs(action):.2f}"


def format_analysis(result):
    """Format observation and model provenance without implying live control."""
    left, top, right, bottom = result.source_rect
    lines = [
        f"Scope: {result.source}",
        (f"Source pixels: ({left}, {top})–({right}, {bottom}) of "
         f"{result.source_size[0]}×{result.source_size[1]}; retained image 480×300."),
        f"Pixel observation: dx={result.dx:.1f}, dy={result.dy:.1f}",
        f"Visual rule (choose_action): {action_name(result.visual_action)}",
    ]
    if result.model_source is None:
        lines.append("Local model prediction: no local model loaded.")
    else:
        model_kind = result.model_kind or "Local model"
        lines.append(f"{model_kind} prediction: {format_model_action(result.model_action)}.")
        lines.append(f"Model source: {result.model_source} ({result.model_samples} samples).")
    if result.model_note:
        lines.append(result.model_note)
    lines.append("Source: this retained image only; no game state or input automation.")
    return "\n".join(lines)


@dataclass(frozen=True)
class Target:
    handle: int
    pid: int
    thread: int
    title: str
    kind: str
    size: tuple[int, int]
    geometry: object | None = None


def selection(start, end, preview, source):
    """Map a reverse or forward drag inward to whole, authorized source pixels."""
    result = []
    for a, b, shown, actual in zip(start, end, preview, source, strict=True):
        if min(shown, actual) <= 0:
            raise ValueError("Invalid dimensions")
        low, high = sorted((a, b))
        first = (max(0, low) * actual + shown - 1) // shown
        last = min(high, shown) * actual // shown
        if first >= last:
            raise ValueError("Drag a larger rectangle")
        result.append((first, last))
    (x, right), (y, bottom) = result
    return x, y, right, bottom


def selection_outward(start, end, preview, source):
    """Map a drag to every source pixel it touches, for privacy redaction only."""
    if (len(start) != 2 or len(end) != 2 or len(preview) != 2 or len(source) != 2
            or any(type(value) is not int for value in (*start, *end, *preview, *source))):
        raise ValueError("Mask selection coordinates must be integers")
    result = []
    for a, b, shown, actual in zip(start, end, preview, source, strict=True):
        if shown <= 0 or actual <= 0:
            raise ValueError("Invalid mask dimensions")
        low = max(0, min(shown, min(a, b)))
        high = max(0, min(shown, max(a, b)))
        if low >= high:
            raise ValueError("Drag a non-empty rectangle to mask")
        first = low * actual // shown
        last = (high * actual + shown - 1) // shown
        first = max(0, min(actual, first))
        last = max(0, min(actual, last))
        if first >= last:
            raise ValueError("Drag a non-empty rectangle to mask")
        result.append((first, last))
    (x, right), (y, bottom) = result
    return x, y, right, bottom


class ScopeCheckLoop:
    """Keep one cancellable foreground-scope check scheduled at a time."""

    def __init__(self, after, after_cancel, is_active, callback, interval_ms=250):
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError("The scope check interval must be a positive integer")
        self._after = after
        self._after_cancel = after_cancel
        self._is_active = is_active
        self._callback = callback
        self._interval_ms = interval_ms
        self._timer = None
        self._enabled = False

    @property
    def pending(self):
        return self._timer is not None

    def start(self):
        self._enabled = True
        self._schedule()

    def stop(self):
        self._enabled = False
        timer = self._timer
        self._timer = None
        if timer is not None:
            try:
                self._after_cancel(timer)
            except Exception:
                pass

    def _schedule(self):
        if self._enabled and self._timer is None and self._is_active():
            self._timer = self._after(self._interval_ms, self._run)

    def _run(self):
        self._timer = None
        if not self._enabled or not self._is_active():
            return
        try:
            self._callback()
        finally:
            self._schedule()


class Windows:
    """Render only the authorized HWND into a bounded memory bitmap."""

    def __init__(self):
        user = ct.WinDLL("user32", use_last_error=True)
        gdi = ct.WinDLL("gdi32", use_last_error=True)
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        self.monitor_callback = ct.WINFUNCTYPE(
            wt.BOOL, wt.HANDLE, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM,
        )
        handle, integer, ptr = wt.HANDLE, ct.c_int, ct.c_void_p

        def bind(lib, name, result, *args):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args
            setattr(self, name, fn)

        bind(user, "EnumWindows", wt.BOOL, self.callback, wt.LPARAM)
        bind(user, "GetForegroundWindow", handle)
        for name in ("IsWindowVisible", "IsIconic", "IsHungAppWindow"):
            bind(user, name, wt.BOOL, handle)
        for name in ("GetShellWindow", "GetDesktopWindow"):
            bind(user, name, handle)
        for name in ("GetWindowTextW", "GetClassNameW"):
            bind(user, name, integer, handle, wt.LPWSTR, integer)
        bind(user, "GetWindowThreadProcessId", wt.DWORD, handle, ct.POINTER(wt.DWORD))
        bind(user, "GetClientRect", wt.BOOL, handle, ct.POINTER(wt.RECT))
        bind(user, "ClientToScreen", wt.BOOL, handle, ct.POINTER(_Point))
        try:
            bind(user, "GetDpiForWindow", wt.UINT, handle)
        except AttributeError:
            self.GetDpiForWindow = None
        bind(user, "MonitorFromWindow", handle, handle, wt.DWORD)
        bind(user, "EnumDisplayMonitors", wt.BOOL, handle, ct.POINTER(wt.RECT),
             self.monitor_callback, wt.LPARAM)
        bind(user, "GetMonitorInfoW", wt.BOOL, handle, ct.POINTER(_MonitorInfo))
        bind(user, "GetSystemMetrics", integer, integer)
        bind(user, "GetDC", wt.HDC, wt.HWND)
        bind(user, "ReleaseDC", integer, wt.HWND, wt.HDC)
        try:
            bind(user, "SetThreadDpiAwarenessContext", ptr, ptr)
        except AttributeError:
            self.SetThreadDpiAwarenessContext = None
        bind(user, "PrintWindow", wt.BOOL, handle, handle, wt.UINT)
        bind(gdi, "CreateCompatibleDC", handle, handle)
        bind(gdi, "CreateDIBSection", handle, handle, ptr, wt.UINT, ptr, handle, wt.DWORD)
        bind(gdi, "SelectObject", handle, handle, handle)
        bind(gdi, "DeleteObject", wt.BOOL, handle)
        bind(gdi, "DeleteDC", wt.BOOL, handle)
        bind(gdi, "BitBlt", wt.BOOL, handle, integer, integer, integer, integer,
             handle, integer, integer, wt.DWORD)
        bind(gdi, "GdiFlush", wt.BOOL)
        dwm = ct.WinDLL("dwmapi", use_last_error=True)
        bind(dwm, "DwmFlush", ct.c_long)

    def foreground_pid(self):
        hwnd = self.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wt.DWORD()
        self.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value

    def identify(self, hwnd):
        try:
            with thread_dpi_awareness_context(self.SetThreadDpiAwarenessContext) as active:
                if not active:
                    return None
                return self._identify(hwnd)
        except Exception:
            return None

    def _identify(self, hwnd):
        if not hwnd or hwnd in (self.GetDesktopWindow(), self.GetShellWindow()):
            return None
        if not self.IsWindowVisible(hwnd) or self.IsIconic(hwnd) or self.IsHungAppWindow(hwnd):
            return None
        pid, rect = wt.DWORD(), wt.RECT()
        thread = self.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        if not thread or pid.value in (0, os.getpid()) or not self.GetClientRect(hwnd, ct.byref(rect)):
            return None
        name, kind = ct.create_unicode_buffer(512), ct.create_unicode_buffer(256)
        if not 0 < self.GetWindowTextW(hwnd, name, len(name)) < len(name) - 1:
            return None
        if not self.GetClassNameW(hwnd, kind, len(kind)) or kind.value in (
                "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return None
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if min(width, height) <= 0 or width * height > 16_777_216:
            return None
        origin, end = _Point(rect.left, rect.top), _Point(rect.right, rect.bottom)
        if not self.ClientToScreen(hwnd, ct.byref(origin)) or not self.ClientToScreen(hwnd, ct.byref(end)):
            return None
        dpi = self.GetDpiForWindow(hwnd)
        monitor_handle = _monitor_handle_value(self.MonitorFromWindow(hwnd, 0))
        topology = self._monitor_topology()
        geometry_module = _window_geometry_module()
        monitor = next((item for item in topology if item.handle == monitor_handle), None)
        if monitor is None:
            return None
        geometry = geometry_module.make_window_geometry(
            client_size=(width, height),
            client_origin=(origin.x, origin.y),
            client_end=(end.x, end.y),
            dpi=dpi,
            monitor_handle=monitor_handle,
            monitor_bounds=monitor.bounds,
            topology=topology,
        )
        return Target(
            hwnd, pid.value, thread, name.value, kind.value, (width, height), geometry,
        )

    def _monitor_topology(self):
        MonitorGeometry = _window_geometry_module().MonitorGeometry

        monitors, errors = [], []

        @self.monitor_callback
        def collect(handle, _dc, _rect, _data):
            try:
                info = _MonitorInfo()
                info.cbSize = ct.sizeof(_MonitorInfo)
                if not self.GetMonitorInfoW(handle, ct.byref(info)):
                    errors.append("monitor info")
                    return False
                monitors.append(MonitorGeometry(
                    _monitor_handle_value(handle),
                    (info.rcMonitor.left, info.rcMonitor.top,
                     info.rcMonitor.right, info.rcMonitor.bottom),
                    bool(info.dwFlags & 1),
                ))
                if len(monitors) > 64:
                    errors.append("monitor count")
                    return False
                return True
            except Exception as error:
                errors.append(error)
                return False

        if not self.EnumDisplayMonitors(None, None, collect, 0) or errors:
            raise OSError("Display topology could not be verified")
        return tuple(monitors)

    def primary_size(self):
        with thread_dpi_awareness_context(self.SetThreadDpiAwarenessContext) as active:
            if not active:
                raise OSError("Thread DPI awareness could not be verified")
            size = (self.GetSystemMetrics(0), self.GetSystemMetrics(1))
            if any(type(value) is not int or value <= 0 for value in size):
                raise OSError("Primary display dimensions are unavailable")
            return size

    def display_geometry(self, dpi_window):
        with thread_dpi_awareness_context(self.SetThreadDpiAwarenessContext) as active:
            if not active or self.GetDpiForWindow is None:
                raise OSError("Thread DPI awareness could not be verified")
            geometry_module = _window_geometry_module()

            topology = self._monitor_topology()
            primary = next((item for item in topology if item.primary), None)
            if primary is None:
                raise OSError("Primary display is unavailable")
            handle = _monitor_handle_value(self.MonitorFromWindow(dpi_window, 0))
            if handle != primary.handle:
                raise OSError("The region overlay is not on the primary display")
            dpi = self.GetDpiForWindow(dpi_window)
            primary_size = (primary.bounds[2] - primary.bounds[0],
                            primary.bounds[3] - primary.bounds[1])
            if primary_size != (self.GetSystemMetrics(0), self.GetSystemMetrics(1)):
                raise OSError("Primary display dimensions changed")
            return geometry_module.make_display_geometry(primary_size, dpi, topology)

    @staticmethod
    def same_display_geometry(expected, current):
        return _window_geometry_module().same_display_geometry(expected, current)

    def targets(self):
        found = []

        @self.callback
        def collect(hwnd, unused):
            item = self.identify(hwnd)
            if item:
                found.append(item)
            return True

        if not self.EnumWindows(collect, 0):
            raise OSError("Window enumeration failed")
        return found

    def render(self, hwnd, size):
        image = None
        try:
            with thread_dpi_awareness_context(self.SetThreadDpiAwarenessContext) as active:
                if not active:
                    raise OSError("Thread DPI awareness could not be verified")
                image = self._render(hwnd, size)
        except Exception:
            if image is not None:
                image.close()
            raise
        return image

    def _render(self, hwnd, size):
        from PIL import Image
        import struct

        w, h = size
        header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        dc = self.CreateCompatibleDC(None)
        if not dc:
            raise OSError("Cannot allocate capture surface")
        bitmap = old = None
        try:
            pixels = ct.c_void_p()
            bitmap = self.CreateDIBSection(dc, header, 0, ct.byref(pixels), None, 0)
            if not bitmap or not pixels.value:
                raise OSError("Cannot allocate bitmap")
            old = self.SelectObject(dc, bitmap)
            if not old or old == ct.c_void_p(-1).value:
                raise OSError("Cannot select bitmap")
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT. Never fall back to desktop capture.
            if not self.PrintWindow(hwnd, dc, 3) or not self.GdiFlush():
                raise OSError("This window does not support preview")
            return Image.frombytes("RGB", size, ct.string_at(pixels, w * h * 4), "raw", "BGRX")
        finally:
            if old and old != ct.c_void_p(-1).value:
                self.SelectObject(dc, old)
            self.DeleteDC(dc)
            if bitmap:
                self.DeleteObject(bitmap)


def snapshot(api, target, *, on_captured=None):
    """A fresh button press authorizes exactly one client-area preview."""
    if not target or not target.handle or not target_identity_matches(
            api, target, api.identify(target.handle)):
        raise ValueError("Window changed. Select it again.")
    frame = api.render(target.handle, target.size)
    try:
        if on_captured is not None:
            on_captured()
        if (not target_identity_matches(api, target, api.identify(target.handle))
                or frame.size != target.size):
            raise ValueError("Window changed during capture")
    except Exception:
        frame.close()
        raise
    return frame


def monitor_snapshot(api, target, source_rect=None, *, on_captured=None):
    """Capture only the authorized window, optionally retaining its authorized crop."""
    frame = snapshot(api, target, on_captured=on_captured)
    if source_rect is None or source_rect == (0, 0, *target.size):
        return frame
    try:
        if (not isinstance(source_rect, (tuple, list)) or len(source_rect) != 4
                or any(type(value) is not int for value in source_rect)):
            raise ValueError("Invalid selected-window crop")
        left, top, right, bottom = source_rect
        width, height = target.size
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("Selected-window crop is outside the authorized client area")
        cropped = frame.crop(tuple(source_rect))
    except Exception:
        frame.close()
        raise
    frame.close()
    return cropped


def capture_masked_monitor_snapshot(api, target, source_rect, masks, *, on_captured=None):
    """Capture one authorized region and apply the bound masks before queueing it."""
    captured = monitor_snapshot(api, target, source_rect, on_captured=on_captured)
    if not masks:
        return captured
    try:
        return apply_exclusion_masks(captured, masks)
    finally:
        captured.close()


def narrow_retained_scope_frame(frame, source_rect, masks, selected_rect):
    """Crop only a strict half-open child and clip inherited exclusions to it."""
    from PIL import Image

    if not isinstance(frame, Image.Image):
        raise ValueError("A retained authorized frame is required")
    if (type(source_rect) not in (tuple, list) or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)):
        raise ValueError("The authorized source bounds are invalid")
    left, top, right, bottom = source_rect
    width, height = frame.size
    if (type(width) is not int or type(height) is not int
            or not (1 <= width <= 8192 and 1 <= height <= 8192)
            or width * height > 16_000_000
            or (right - left, bottom - top) != (width, height)):
        raise ValueError("The retained frame no longer matches its authorized source bounds")
    if (type(selected_rect) not in (tuple, list) or len(selected_rect) != 4
            or any(type(value) is not int for value in selected_rect)):
        raise ValueError("Choose integer half-open bounds inside the retained frame")
    x1, y1, x2, y2 = selected_rect
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError("The new bounds must stay inside the retained authorized frame")
    if (x1, y1, x2, y2) == (0, 0, width, height):
        raise ValueError("Choose a smaller region inside the retained frame")
    if type(masks) not in (tuple, list) or len(masks) > 64:
        raise ValueError("The inherited exclusion masks are invalid")
    translated = []
    for rect in masks:
        if (type(rect) not in (tuple, list) or len(rect) != 4
                or any(type(value) is not int for value in rect)):
            raise ValueError("An inherited exclusion mask has invalid bounds")
        mx1, my1, mx2, my2 = rect
        if not (0 <= mx1 < mx2 <= width and 0 <= my1 < my2 <= height):
            raise ValueError("An inherited exclusion mask is outside the retained frame")
        cx1, cy1, cx2, cy2 = max(x1, mx1), max(y1, my1), min(x2, mx2), min(y2, my2)
        if cx1 < cx2 and cy1 < cy2:
            translated.append((cx1 - x1, cy1 - y1, cx2 - x1, cy2 - y1))
    cropped = frame.crop((x1, y1, x2, y2))
    child = None
    try:
        child = apply_exclusion_masks(cropped, translated) if translated else cropped.copy()
        visible = visible_vision_pixel_count(child.size, tuple(translated))
        return child, (left + x1, top + y1, left + x2, top + y2), tuple(translated), visible
    except Exception:
        if child is not None:
            child.close()
        raise
    finally:
        cropped.close()


def primary_display_scope_is_current(api, dpi_window, expected_geometry, expected_size):
    """Recheck primary DPI through a live window known to be on that monitor."""
    try:
        if (expected_geometry is None or type(dpi_window) is not int or dpi_window <= 0
                or type(expected_size) not in (tuple, list) or len(expected_size) != 2
                or any(type(value) is not int or value <= 0 for value in expected_size)
                or getattr(expected_geometry, "primary_size", None) != tuple(expected_size)):
            return False
        if not dpi_window:
            return False
        current_geometry = api.display_geometry(dpi_window)
        return (
            api.primary_size() == tuple(expected_size)
            and api.same_display_geometry(expected_geometry, current_geometry) is True
        )
    except Exception:
        return False


def focus_was_lost(application_pid, foreground_pid):
    """Fail closed when another process owns the foreground window."""
    return foreground_pid != application_pid


def foreground_application_is_current(api, application_pid=None):
    """Return whether the running application still owns the foreground window."""
    if application_pid is None:
        application_pid = os.getpid()
    if type(application_pid) is not int or application_pid <= 0:
        return False
    try:
        foreground_pid = api.foreground_pid()
        if type(foreground_pid) is not int or foreground_pid <= 0:
            return False
        return foreground_pid == application_pid
    except Exception:
        return False


def foreground_scope_is_current(api, target, application_pid=None):
    """Return whether the app is foreground and its selected window is unchanged."""
    return (
        target is not None
        and foreground_application_is_current(api, application_pid)
        and api_target_is_current(api, target)
    )


def api_target_is_current(api, target):
    """Check one selected window identity without trusting cached handles."""
    try:
        return target is not None and target_identity_matches(
            api, target, api.identify(target.handle),
        )
    except Exception:
        return False


def target_identity_matches(api, expected, current):
    """Require both ordinary window identity and a valid matching geometry snapshot."""
    if expected is None or current is None:
        return False
    if (expected.handle, expected.pid, expected.thread, expected.title,
            expected.kind, expected.size) != (
            current.handle, current.pid, current.thread, current.title,
            current.kind, current.size):
        return False
    if expected.geometry is None or current.geometry is None:
        return False
    try:
        return _window_geometry_module().same_window_geometry(
            expected.geometry, current.geometry,
        ) is True
    except Exception:
        return False


def _practice_model_digest(candidate):
    """Fingerprint the fixed PlayStyle fields used by one practice session."""
    import hashlib

    try:
        ready = candidate.ready is True
        recorded = tuple(candidate.recorded_samples())
        trained = tuple(candidate.trained_samples()) if ready else ()
        data = json.dumps(
            {
                "schema": "shadowplayer-practice-playstyle/1",
                "ready": ready,
                "recorded_samples": recorded,
                "trained_samples": trained,
            },
            sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode("utf-8")
    except Exception as error:
        raise ValueError("The selected PlayStyle could not be fingerprinted safely") from error
    if len(data) > 2_000_000:
        raise ValueError("The selected PlayStyle is outside the bounded practice limit")
    return hashlib.sha256(data).hexdigest()


def _practice_model_runtime_snapshot(candidate):
    """Capture cheap immutable PlayStyle identities for recurring Practice polls."""
    ticks = getattr(candidate, "_ticks", None)
    if ticks is None:
        raise ValueError("The selected PlayStyle has no verifiable sample store")
    count = len(ticks)
    return (
        candidate.ready is True,
        candidate.sample_count,
        candidate.latest_timestamp,
        getattr(candidate, "_model", None),
        ticks,
        ticks[0] if count else None,
        ticks[-1] if count else None,
    )


def _practice_model_runtime_is_current(candidate, expected):
    """Check supported PlayStyle API changes without serializing or rebuilding a model."""
    if type(expected) is not tuple or len(expected) != 7:
        return False
    try:
        ticks = getattr(candidate, "_ticks", None)
        if ticks is None:
            return False
        count = len(ticks)
        first = ticks[0] if count else None
        last = ticks[-1] if count else None
        return (
            candidate.ready is expected[0]
            and candidate.sample_count == expected[1]
            and candidate.latest_timestamp == expected[2]
            and getattr(candidate, "_model", None) is expected[3]
            and ticks is expected[4]
            and first is expected[5]
            and last is expected[6]
        )
    except Exception:
        return False


def _practice_poll_owner_is_current(context, run, window, round_id, *,
                                    current_context, current_run, current_window,
                                    current_round_id):
    """Match one poll callback to the exact live Practice round."""
    return (
        context is current_context
        and run is current_run
        and window is current_window
        and context.get("run") is run
        and context.get("window") is window
        and type(round_id) is int and round_id > 0
        and type(current_round_id) is int and current_round_id == round_id
        and context.get("round_id") == round_id
    )


def _practice_poll_ticket_is_current(context, run, window, round_id, timer_id, *,
                                     current_context, current_run, current_window,
                                     current_round_id, current_timer_id,
                                     ticket, current_ticket):
    """Reject cancelled, delayed, repeated, or cross-round poll callbacks."""
    return (
        ticket is not None and ticket is current_ticket
        and (
            (timer_id is None and current_timer_id is None)
            or (timer_id is not None and timer_id == current_timer_id)
        )
        and _practice_poll_owner_is_current(
            context, run, window, round_id,
            current_context=current_context, current_run=current_run,
            current_window=current_window, current_round_id=current_round_id,
        )
    )


def _practice_close_callback_is_current(context, closed_window, *,
                                        current_context, current_window):
    """Only let the currently owned window release its Practice reservation."""
    return (
        context is current_context
        and closed_window is current_window
        and context.get("window") is closed_window
    )


def authorized_source_is_current(api, target, source_label, application_pid=None):
    """Allow either one selected window or the explicitly selected single display crop."""
    if target is not None:
        return foreground_scope_is_current(api, target, application_pid)
    return (
        source_label == "Primary display selection"
        and foreground_application_is_current(api, application_pid)
    )


def authorized_visual_source_is_current(api, target, source_label, expected_geometry,
                                        expected_size, dpi_window, application_pid=None):
    """Recheck saved primary display geometry without changing selected-window checks."""
    if not authorized_source_is_current(api, target, source_label, application_pid):
        return False
    if target is not None:
        return True
    return primary_display_scope_is_current(
        api, dpi_window, expected_geometry, expected_size,
    )


def _source_callback_is_current(source_is_current, api, target, source_label, application_pid):
    if not authorized_source_is_current(api, target, source_label, application_pid):
        return False
    if source_is_current is None:
        return True
    if not callable(source_is_current):
        return False
    try:
        return source_is_current() is True
    except Exception:
        return False


def authorized_monitor_snapshot(api, target, source_rect, masks, application_pid=None,
                                *, on_captured=None):
    """Capture only while foreground and target identity checks succeed before and after."""
    if target is None or not foreground_scope_is_current(api, target, application_pid):
        raise PermissionError("Foreground or selected-window authorization could not be verified")
    image = capture_masked_monitor_snapshot(
        api, target, source_rect, masks, on_captured=on_captured,
    )
    try:
        if not foreground_scope_is_current(api, target, application_pid):
            raise PermissionError("Foreground or selected-window authorization changed during capture")
    except Exception:
        image.close()
        raise
    return image


def preview_delivery_is_current(api, target, token, current_generation, running,
                                application_pid=None):
    """Reject stale preview entries and require foreground ownership at UI delivery."""
    return (
        type(token) is int and token == current_generation and running is True
        and target is not None
        and foreground_scope_is_current(api, target, application_pid)
    )


def authorize_ai_transport(gate, token, api, target, source_label=None, application_pid=None,
                           *, source_is_current=None):
    """Consume one request token only while the selected app scope remains authorized."""
    if not _source_callback_is_current(
            source_is_current, api, target, source_label, application_pid):
        gate.revoke(token)
        return False
    if not gate.authorize(token):
        return False
    if not _source_callback_is_current(
            source_is_current, api, target, source_label, application_pid):
        gate.revoke(token)
        return False
    return True


def ai_result_scope_is_current(session, token, api, request_target, current_target,
                               request_source, current_source, current_frame, request_frame,
                               current_rect, request_rect, current_source_size,
                               request_source_size, current_masks, request_masks,
                               current_config, request_config, application_pid=None,
                               *, source_is_current=None):
    """Require the same explicitly authorized source, frame, and configuration."""
    return (
        session.accepts_result(token)
        and ((request_target is None and current_target is None)
             or target_identity_matches(api, request_target, current_target))
        and request_source == current_source
        and (request_target is not None or request_source == "Primary display selection")
        and current_frame is request_frame
        and current_rect == request_rect
        and current_source_size == request_source_size
        and tuple(current_masks) == tuple(request_masks)
        and current_config is request_config
        and _source_callback_is_current(
            source_is_current, api, request_target, request_source, application_pid,
        )
    )


def confirmed_package_replacement(current, candidate, confirmed, clear_scope):
    """Clear the old authorized scope only when a replacement package is confirmed."""
    replacement = confirmed_learning_candidate(current, candidate, confirmed)
    if replacement is current:
        return current
    clear_scope()
    return replacement


def publish_preview_entry(results, lock, entry, stop_event, generation_getter):
    """Publish one preview only if its worker still owns the active generation."""
    with lock:
        try:
            current_generation = generation_getter()
        except Exception:
            current_generation = None
        if stop_event.is_set() or entry[0] != current_generation:
            if entry[1] is not None:
                entry[1].close()
            return False
        while True:
            try:
                _old_token, image, _timestamp, _error = results.get_nowait()
            except Empty:
                break
            if image is not None:
                image.close()
        try:
            results.put_nowait(entry)
        except Exception:
            if entry[1] is not None:
                entry[1].close()
            return False
        return True


def publish_preview_failure(results, lock, token, stop_event, reason, generation_getter):
    """Publish only the current worker's failure; stale workers cannot revoke newer state."""
    with lock:
        try:
            current_generation = generation_getter()
        except Exception:
            current_generation = None
        if stop_event.is_set() or token != current_generation:
            return False
        stop_event.set()
        while True:
            try:
                _old_token, image, _timestamp, _error = results.get_nowait()
            except Empty:
                break
            if image is not None:
                image.close()
        try:
            results.put_nowait((token, None, None, reason))
        except Exception:
            return False
        return True


def _format_scope_scene_review(result, scene_review):
    """Format category evidence for one already-verified scope-reading frame."""
    events = getattr(result, "events", None)
    located = getattr(scene_review, "located", None)
    needs_review = getattr(scene_review, "needs_review", None)
    unreported = getattr(scene_review, "unreported_kinds", None)
    verification = getattr(scene_review, "verification", None)
    if (type(events) is not tuple or type(located) is not tuple
            or type(needs_review) is not tuple or type(unreported) is not tuple
            or verification is None):
        raise ValueError("The scope-reading category review is invalid")

    category_labels = {
        "icon": "Icon", "character": "Character", "object": "Object",
        "terrain": "Terrain", "interface": "Interface", "objective": "Objective",
        "dialogue": "Dialogue", "menu": "Menu", "status_bar": "Status bar",
        "event": "Event", "unknown": "Unknown",
    }
    reason_labels = {
        "blank-content": "The name or meaning is blank.",
        "low-confidence": "Model-reported confidence is below 0.75.",
        "unknown-category": "The category is unknown.",
        "numeric-conflict": "A same-field numeric conflict blocks positive review.",
        "numeric-conflict-blocks-positive-review":
            "A same-field numeric conflict blocks positive review.",
        "same-box-category-conflict":
            "The same image region has conflicting categories and needs manual review.",
    }

    def format_item(item, *, require_sufficient_evidence):
        index = getattr(item, "index", None)
        kind = getattr(item, "scene_kind", None)
        box = getattr(item, "source_box", None)
        confidence = getattr(item, "confidence", None)
        reasons = tuple(getattr(item, "reasons", ()) or ())
        if (type(index) is not int or not 0 <= index < len(events)
                or type(kind) is not str or kind not in category_labels
                or getattr(events[index], "scene_kind", "unknown") != kind
                or type(box) is not tuple or len(box) != 4
                or any(type(value) is not int for value in box)
                or box[0] >= box[2] or box[1] >= box[3]
                or type(confidence) not in (int, float) or not isfinite(confidence)
                or not 0.0 <= confidence <= 1.0
                or require_sufficient_evidence and (
                    kind == "unknown" or confidence < 0.75 or reasons
                )):
            raise ValueError("The scope-reading category evidence is invalid")
        event = events[index]
        confidence_text = _model_confidence_text(confidence)
        prefix = (
            f"{category_labels[kind]} · {_safe_visual_display_text(event.name)} · "
            f"{_safe_visual_display_text(event.meaning)} · crop pixels {box} · "
            f"model-reported confidence {confidence_text}"
        )
        return prefix

    conflicts = tuple(getattr(verification, "conflicts", ()) or ())
    lines = [
        "\nSCENE CATEGORY REVIEW",
        "This review describes only the confirmed frame. Event order is not a sequence across time.",
        "Model-reported confidence is not calibrated. Frame coverage does not measure understanding.",
    ]
    if conflicts:
        lines.append("A same-field numeric conflict blocks all positive scene classifications.")

    lines.append("Located with sufficient evidence at confidence 0.75 or higher:")
    positive_items = () if conflicts else located
    if positive_items:
        lines.extend(
            f"• {format_item(item, require_sufficient_evidence=True)}"
            for item in positive_items
        )
    else:
        lines.append("None for this frame.")

    lines.append("Needs manual review:")
    if needs_review:
        for item in needs_review:
            reasons = tuple(getattr(item, "reasons", ()) or ())
            message = " ".join(reason_labels.get(reason, "Manual review is required.")
                               if type(reason) is str else "Manual review is required."
                               for reason in reasons)
            if not message:
                message = "Manual review is required."
            lines.append(
                f"• {format_item(item, require_sufficient_evidence=False)} · {message}"
            )
    else:
        lines.append("None for this frame.")

    lines.append("Categories not reported by this response:")
    if unreported:
        if any(type(kind) is not str or kind not in category_labels or kind == "unknown"
               for kind in unreported):
            raise ValueError("The scope-reading category summary is invalid")
        labels = ", ".join(category_labels[kind] for kind in unreported)
        lines.append(f"• {labels}")
    else:
        lines.append("None.")
    lines.append("Unreported categories may still be present. Their absence was not checked.")
    return "\n".join(lines)


def format_ai_result(result, frame_timestamp=None, *, visual_verification=None,
                     source_size=None, png_size=None, frame_change_summary=None,
                     authorized_source_rect=None, signal_evidence=None,
                     scope_scene_review=None):
    """Format all returned visual text and events without implying image data in text-only mode."""
    lines = [f"Captured source-frame time: {frame_timestamp or 'unknown local time'}."]
    modality = getattr(result, "modality", "vision")
    visual = modality in ("vision", "scope_reading")
    if visual and authorized_source_rect is not None:
        rect = authorized_source_rect
        if (not isinstance(rect, (tuple, list)) or len(rect) != 4
                or any(type(value) is not int for value in rect)
                or rect[0] >= rect[2] or rect[1] >= rect[3]):
            raise ValueError("The authorized source rectangle is invalid")
        lines.append(
            f"Authorized source pixels: {tuple(rect)}. Observation boxes below are relative to this crop."
        )
    if modality == "scope_reading":
        lines.append(
            "Read-only general image interpretation. It may miss, misread, or omit visible information; "
            "no action suggestion was requested or applied."
        )
    elif modality == "text":
        lines.append(
            "Text-only numeric review: no image was sent. OCR, visible text, and UI-event "
            "recognition were not requested or performed."
        )
    elif not visual:
        lines.append("Unknown response mode. No image interpretation is available.")

    if visual:
        rows = tuple(getattr(result, "text", ()) or ())
        if rows:
            lines.append("OCR / visible text:")
            for row in rows:
                value = f" = {_safe_visual_value(row.value)}" if row.value is not None else ""
                bounds = f" @ {row.bounds}" if row.bounds is not None else ""
                lines.append(
                    f"• {_safe_visual_display_text(row.text)} "
                    f"[{_safe_visual_display_text(row.language)}, model-reported confidence "
                    f"{_model_confidence_text(row.confidence)}]{value}{bounds}"
                )
        else:
            lines.append("OCR / visible text: no text returned.")
        events = tuple(getattr(result, "events", ()) or ())
        if events:
            for event in events:
                lines.append(
                    f"UI event #{event.order + 1}: {_safe_visual_display_text(event.name)} — "
                    f"{_safe_visual_display_text(event.meaning)} "
                    f"(model-reported confidence {_model_confidence_text(event.confidence)}, {event.bounds})"
                )
        else:
            lines.append("UI events: none returned.")
        if modality == "scope_reading" and scope_scene_review is not None:
            lines.extend(_format_scope_scene_review(result, scope_scene_review).splitlines())

    suggestion = getattr(result, "suggestion", None) if modality != "scope_reading" else None
    if modality == "text":
        if suggestion is None:
            lines.append("Numeric action suggestion: none.")
        elif suggestion.action is None:
            lines.append(f"Numeric action suggestion: unknown ({_model_confidence_text(suggestion.confidence)}).")
        else:
            lines.append(
                f"Numeric action suggestion: {suggestion.action.title()} "
                f"({_model_confidence_text(suggestion.confidence)}) — "
                f"{_safe_visual_display_text(suggestion.reason)}"
            )
    elif visual and modality != "scope_reading":
        if suggestion is None:
            lines.append("Action suggestion: none.")
        elif suggestion.action is None:
            lines.append(f"Action suggestion: unknown ({_model_confidence_text(suggestion.confidence)}).")
        else:
            lines.append(
                f"Action suggestion: {suggestion.action.title()} "
                f"({_model_confidence_text(suggestion.confidence)}) — "
                f"{_safe_visual_display_text(suggestion.reason)}"
            )
        lines.append("No suggested action was executed. Review or reject it below.")
        if visual_verification is not None and not visual_action_review_is_allowed(
                result, visual_verification, signal_evidence):
            if tuple(getattr(visual_verification, "conflicts", ())):
                lines.append(
                    "A same-field numeric conflict blocks acceptance of the entire vision response. "
                    "The suggestion cannot be accepted as a training label."
                )
            else:
                lines.append(
                    "Signal and paddle must each have one clear, correctly located event. "
                    "The suggestion cannot be accepted as a training label."
                )
        if signal_evidence is not None:
            lines.append("Signal located." if signal_evidence.signal_located else "Signal needs manual review.")
            lines.append("Paddle located." if signal_evidence.paddle_located else "Paddle needs manual review.")
    if visual and visual_verification is not None:
        lines.append("\nPIXEL-BOUNDARY REVIEW")
        lines.extend(format_visual_observation_review(
            result, visual_verification, source_size=source_size,
            png_size=png_size, frame_change_summary=frame_change_summary,
        ).splitlines())
    return "\n".join(lines)


def replace_text_contents(widget, text):
    """Replace a read-only text widget's complete content and leave it non-editable."""
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    if text:
        widget.insert("1.0", text)
    widget.configure(state="disabled")


def _contains_configured_secret(values, configured_secrets) -> bool:
    if not configured_secrets:
        return False
    try:
        return redact_configured_secrets(values, configured_secrets) != values
    except (TypeError, ValueError):
        return True


def visual_response_contains_configured_secret(result, configured_secrets) -> bool:
    """Reject configured secrets both before and after visual display sanitization."""
    if not configured_secrets:
        return False
    values = []

    def add_text(value):
        if isinstance(value, str):
            values.extend((value, _safe_visual_display_text(value)))

    try:
        for row in getattr(result, "text", ()):
            add_text(getattr(row, "text", ""))
            add_text(getattr(row, "language", ""))
            add_text(getattr(row, "value", None))
        for row in getattr(result, "events", ()):
            add_text(getattr(row, "name", ""))
            add_text(getattr(row, "meaning", ""))
        suggestion = getattr(result, "suggestion", None)
        if suggestion is not None:
            add_text(getattr(suggestion, "reason", ""))
        return _contains_configured_secret(values, configured_secrets)
    except Exception:
        return True


def _safe_configured_text(value, configured_secrets) -> str:
    if not isinstance(value, str):
        return "Sensitive content was omitted."
    try:
        return redact_configured_secrets(value, configured_secrets)
    except (TypeError, ValueError):
        return "Sensitive content was omitted."


def _replace_verified_bytes(target: Path, data: bytes, prefix: str) -> None:
    stage = target.parent / f"{prefix}{uuid.uuid4().hex}.tmp"
    stage_identity = None
    try:
        write_verified_exclusive(stage, data)
        stage_stat = stage.lstat()
        if not stat.S_ISREG(stage_stat.st_mode):
            raise OSError("Verified staging path is not a regular file")
        stage_identity = (stage_stat.st_dev, stage_stat.st_ino)
        if stage.read_bytes() != data:
            raise OSError("Verified staging bytes changed before replacement")
        latest = stage.lstat()
        if (not stat.S_ISREG(latest.st_mode)
                or (latest.st_dev, latest.st_ino) != stage_identity):
            raise OSError("Verified staging file changed before replacement")
        os.replace(stage, target)
        stage_identity = None
    finally:
        if stage_identity is not None:
            try:
                current = stage.lstat()
                if (stat.S_ISREG(current.st_mode)
                        and (current.st_dev, current.st_ino) == stage_identity):
                    stage.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass


def prepare_monitor_log_bytes(entries, reviews, *, configured_secrets=()):
    """Validate and freeze bounded status events and reviewed AI decisions as JSON bytes."""
    if (not isinstance(entries, (tuple, list)) or len(entries) > 200
            or any(not isinstance(item, str) or len(item) > 2000 for item in entries)):
        raise ValueError("Invalid monitor log entries")
    if not isinstance(reviews, (tuple, list)) or len(reviews) > 64:
        raise ValueError("Invalid AI review history")
    decisions = []
    for row in reviews:
        decisions.append({
            "action": row.action,
            "accepted": row.accepted,
            "training_label_added": row.training_label_added,
            "reason": row.reason,
            "suggestion_reason": row.suggestion_reason,
            "confidence": row.confidence,
            "provider_mode": row.provider_mode,
            "provider": row.provider,
            "model": row.model,
        })
    text_values = list(entries)
    text_values.extend(
        value for row in decisions
        for value in (row["reason"], row["suggestion_reason"], row["model"])
    )
    if _contains_configured_secret(text_values, configured_secrets):
        raise ValueError("The monitor log contains configured sensitive data and was not saved")
    payload = json.dumps({
        "schema": "shadowplayer-monitor-log/1",
        "signature": "OpenAI-Codex",
        "events": list(entries),
        "ai_reviews": decisions,
    }, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    return payload


def save_monitor_log(path, entries, reviews, *, configured_secrets=()):
    """Save bounded status events and reviewed AI decisions to a new local JSON file."""
    payload = prepare_monitor_log_bytes(
        entries, reviews, configured_secrets=configured_secrets,
    )
    write_verified_exclusive(Path(path), payload)


def app_preferences_path(local_app_data=None):
    """Return the per-user preferences path without creating it."""
    base = local_app_data if local_app_data is not None else os.environ.get("LOCALAPPDATA")
    if not isinstance(base, str) or not base.strip():
        return None
    candidate = Path(base)
    if not candidate.is_absolute() or str(candidate).startswith(("\\\\", "//")):
        return None
    return candidate / "ShadowPlayer" / "app-preferences.json"


def _valid_display_language_code(value):
    return type(value) is str and value in DISPLAY_LANGUAGE_CODES


def _read_consented_app_preferences(path):
    if path is None:
        return None
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(16 * 1024 + 1)
        if len(payload) > 16 * 1024:
            return None
        document = json.loads(payload.decode("utf-8"))
        if (not isinstance(document, dict)
                or document.get("schema") != APP_PREFERENCE_SCHEMA
                or document.get("storage_consent") is not True
                or document.get("sidebar_mode") not in HOME_PANEL_MODES):
            return None
        return document
    except (OSError, UnicodeError, ValueError, TypeError):
        return None


def load_saved_display_language(path):
    """Read only a previously consented, bounded display-language preference."""
    document = _read_consented_app_preferences(path)
    if document is None:
        return None
    value = document.get("display_language")
    return value if _valid_display_language_code(value) else None


def _startup_display_language(saved_code):
    return saved_code if _valid_display_language_code(saved_code) else "en-US"


def _apply_saved_startup_language(language_module, initial_selection_serial, saved_code):
    if language_module.selection_serial() == initial_selection_serial:
        language_module.select(_startup_display_language(saved_code))
    return saved_code


def _display_language_code_for_name(name, language_names):
    if type(name) is not str or not isinstance(language_names, dict):
        raise ValueError("Choose a supported display language")
    matches = [code for code, label in language_names.items() if label == name]
    if len(matches) != 1 or not _valid_display_language_code(matches[0]):
        raise ValueError("Choose a supported display language")
    return matches[0]


def _apply_display_language_choice(name, language_module, controller):
    code = _display_language_code_for_name(name, language_module.LANGUAGE_NAMES)
    language_module.select(code)
    controller.refresh()
    return code


def _valid_recent_projects(value):
    if not isinstance(value, list):
        return []
    accepted = []
    for row in value[:10]:
        if not isinstance(row, dict):
            continue
        path = row.get("path")
        count = row.get("sample_count")
        updated_at = row.get("updated_at")
        if (not isinstance(path, str) or len(path) > 2048 or path.startswith(("\\\\", "//"))
                or not Path(path).is_absolute() or Path(path).suffix.lower() != ".zip"
                or type(count) is not int or not 0 <= count <= 2048
                or not isinstance(updated_at, str) or len(updated_at) > 64):
            continue
        accepted.append({
            "path": path,
            "name": Path(path).name[:128],
            "sample_count": count,
            "updated_at": updated_at,
        })
    return accepted


def load_app_preferences(path):
    """Load only preferences that were previously saved with explicit consent."""
    defaults = {"storage_consent": False, "sidebar_mode": "quick_links", "recent_projects": []}
    document = _read_consented_app_preferences(path)
    if document is None:
        return defaults
    return {
        "storage_consent": True,
        "sidebar_mode": document["sidebar_mode"],
        "recent_projects": _valid_recent_projects(document.get("recent_projects", [])),
    }


def save_app_preferences(
        path, sidebar_mode, storage_consent, recent_projects=(), *, display_language=None):
    """Save local home preferences only after the user selects storage consent."""
    if (
        sidebar_mode not in HOME_PANEL_MODES
        or type(storage_consent) is not bool
        or (display_language is not None and not _valid_display_language_code(display_language))
    ):
        raise ValueError("Invalid app preference")
    if path is None:
        return False
    document = {"schema": APP_PREFERENCE_SCHEMA, "storage_consent": storage_consent}
    if storage_consent:
        document["sidebar_mode"] = sidebar_mode
        document["recent_projects"] = _valid_recent_projects(list(recent_projects))
        if display_language is not None:
            document["display_language"] = display_language
    encoded = json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _replace_verified_bytes(target, encoded, ".shadowplayer-preferences-")
    return True


def format_teach_comparison_prediction(result):
    """Format one comparison result without treating an abstention as neutral."""
    prediction = getattr(result, "prediction", None)
    status = getattr(result, "model_status", "unavailable")
    reason = getattr(result, "reason_code", "unknown")
    if status == "unavailable":
        return "Unavailable", reason
    if prediction is None:
        return "Unknown", reason
    direction = getattr(result, "predicted_direction", None)
    if direction == 0:
        action = f"{prediction:g} (pause/release)" if type(prediction) is float else "0 (pause/release)"
    else:
        direction_text = "left" if direction == -1 else "right" if direction == 1 else "unknown direction"
        action = f"{prediction:g} ({direction_text})" if type(prediction) is float else f"{prediction} ({direction_text})"
    return action, reason


def format_teach_comparison_reason(reason):
    """Use clear labels for model support, uncertainty, and temporal boundaries."""
    return {
        "supported": "Supported prediction",
        "untrained": "PlayStyle not trained",
        "insufficient_support": "Nearby demonstrations insufficient",
        "conflicting_actions": "Nearby demonstrations conflict",
        "unknown": "No temporal prediction",
        "unavailable_model": "No trained temporal model",
        "time_gap": "A time gap or skipped observation reset the temporal comparison.",
        "fixed_rule": "Fixed reference rule",
    }.get(reason, reason)


def format_teach_comparison_direction(direction):
    """Display a discrete direction without conflating zero and unknown."""
    return {-1: "-1 (left)", 0: "0 (pause/release)", 1: "+1 (right)"}.get(
        direction, "unknown",
    )


def format_teach_timing_event(event):
    """Describe a transition using its original observation rows."""
    directions = {-1: "left", 0: "zero", 1: "right"}
    kind = {"enter_zero": "enter zero", "leave_zero": "leave zero", "reverse": "direct reversal"}
    label = f"{kind[event.kind]} {directions[event.before]} to {directions[event.after]}"
    details = [f"{event.status} · {label}"]
    if event.demonstration_row is not None:
        details.append(f"demo row {event.demonstration_row} at {event.demonstration_time:.3f}s")
    if event.prediction_row is not None:
        details.append(f"prediction row {event.prediction_row} at {event.prediction_time:.3f}s")
    if event.offset_seconds is not None and event.status != "exact":
        delta = event.offset_seconds
        timing = "late" if delta > 0 else "early" if delta < 0 else "same time"
        details.append(f"{abs(delta):.3f}s {timing}")
    if event.status in ("missed", "extra") and event.offset_seconds is None:
        details.append("offset unknown")
    if event.wrong_direction:
        details.append("opposite direction for the same transition type")
    if getattr(event, "different_transition", False):
        details.append("different transition types at this pair")
    return " · ".join(details)


def format_teach_timing_summary(comparison):
    labels = {
        "play_style": "PlayStyle",
        "temporal_imitation": "Temporal",
        "fixed_dx_rule": "Fixed dx rule reference",
    }
    lines = [
        "Same-round offline timing comparison. Each transition uses two adjacent observations.",
        "Exact means the same direction change at the same pair. Missed and extra count unmatched transitions.",
        "Offsets compare observation times only. Repeated matches or unknown gaps can make an offset unavailable.",
        "Zero is an observed value. These times do not measure key duration, reaction time or cause.",
    ]
    for item in comparison.timing:
        lines.append(
            f"{labels[item.strategy]} ({item.model_status}) · "
            f"{item.comparable_pairs} comparable pairs, {item.unknown_pairs} unknown pairs. "
            f"Demonstrated {item.demonstration_events}, predicted {item.prediction_events}. "
            f"Exact {item.exact}, missed {item.missed}, extra {item.extra}, "
            f"undetermined {item.unknown} demonstrated transitions."
        )
    return "\n".join(lines)


def format_teach_comparison_summary(comparison):
    """Build a bounded, denominator-explicit summary for the read-only Teach view."""
    lines = [
        format_teach_timing_summary(comparison),
        "",
        "Read-only comparison against the frozen model from before this Teach round.",
        "Predictions use each position before its demonstrated action is compared. This is not gameplay or a win rate. It is not an independent holdout.",
        "Seen means the exact dx/dy pose occurred in prior training rows. Repeated poses in this round are not independent test cases.",
        "Coverage is predicted rows / the full group. Direction agreement is matching directions / that same full group. Unknown is not zero; zero is an explicit pause/release.",
        "The fixed dx rule is a named reference only. It is not a model fallback or ground truth. Temporal predictions are unavailable when no pre-round temporal model exists.",
        "Float magnitude error is reported separately only when both prediction and demonstration are continuous values. Matching direction does not imply matching magnitude.",
        "Demonstrated turns count only adjacent non-zero directions in the same source and continuous segment. Gaps, unknown states, pauses, and source changes break a turn.",
        "",
    ]
    strategy_labels = {
        "play_style": "PlayStyle model",
        "temporal_imitation": "Temporal model",
        "fixed_dx_rule": "Fixed dx rule reference",
    }
    partition_labels = {"all": "All rows", "seen": "Seen poses", "unseen": "Previously unseen poses"}
    for strategy in ("play_style", "temporal_imitation", "fixed_dx_rule"):
        group = [item for item in comparison.summaries if item.strategy == strategy]
        status = next((item.model_status for item in group if item.partition == "all"), "unavailable")
        lines.append(f"{strategy_labels.get(strategy, strategy)} — {status}.")
        for summary in group:
            if summary.partition == "source":
                label = f"Source: {summary.source_category}"
            else:
                label = partition_labels.get(summary.partition, summary.partition)
            denom = summary.denominator
            if not denom:
                counts = "No rows in this group."
            elif summary.model_status == "unavailable":
                counts = f"{denom} rows; unavailable {summary.unavailable_count}; no predictions."
            else:
                coverage = "n/a" if summary.coverage is None else f"{summary.coverage:.1%}"
                agreement = "n/a" if summary.direction_accuracy is None else f"{summary.direction_accuracy:.1%}"
                counts = (
                    f"{denom} rows; predicted {summary.predicted_count}; "
                    f"direction match {summary.direction_match_count}; mismatch {summary.direction_mismatch_count}; "
                    f"unknown {summary.unknown_count}; unavailable {summary.unavailable_count}; "
                    f"coverage {coverage}; direction agreement {agreement} (both rates use {denom} as denominator)."
                )
            reasons = ", ".join(
                f"{format_teach_comparison_reason(name)} {count}"
                for name, count in summary.reason_counts
            ) or "none"
            magnitude = (
                f"{summary.float_magnitude_error_count} float pairs, MAE {summary.float_magnitude_mae:.6g}"
                if summary.float_magnitude_mae is not None
                else f"{summary.float_magnitude_error_count} float pairs, MAE unavailable"
            )
            lines.append(
                f"  {label}: {counts} Reasons: {reasons}. "
                f"Demonstrated pauses {summary.demonstrated_pause_count}, turns {summary.demonstrated_turn_count}; "
                f"predicted pauses {summary.predicted_pause_count}, turns {summary.predicted_turn_count}. "
                f"Magnitude error: {magnitude}."
            )
        strategy_rows = tuple(
            row for row in comparison.rows
            if getattr(row, strategy if strategy != "temporal_imitation" else "temporal") is not None
        )
        def first_row(match):
            for row in strategy_rows:
                result = getattr(row, strategy if strategy != "temporal_imitation" else "temporal")
                if match(result):
                    return f"row {row.row_number} at {row.timestamp:.3f}s ({row.source_category})"
            return "none"
        mismatch = first_row(lambda result: result.direction_match is False)
        refusal = first_row(lambda result: result.prediction is None and result.model_status != "unavailable")
        lines.append(f"  First direction mismatch: {mismatch}. First refusal/unknown: {refusal}.")
    return "\n".join(lines)


def format_teach_comparison_headline(comparison):
    """Show the primary result and first PlayStyle difference before long details."""
    summary = next(
        (item for item in comparison.summaries
         if item.strategy == "play_style" and item.partition == "all"),
        None,
    )
    if summary is None:
        first = "PlayStyle summary unavailable."
    elif summary.model_status == "unavailable":
        first = (
            f"PlayStyle is untrained. {summary.denominator} rows were observed, "
            "but no model predictions or accuracy rate are available."
        )
    else:
        coverage = "n/a" if summary.coverage is None else f"{summary.coverage:.1%}"
        agreement = "n/a" if summary.direction_accuracy is None else f"{summary.direction_accuracy:.1%}"
        first = (
            f"PlayStyle: predicted {summary.predicted_count}/{summary.denominator}; "
            f"direction match {summary.direction_match_count}, mismatch {summary.direction_mismatch_count}, "
            f"unknown {summary.unknown_count}; coverage {coverage}, "
            f"direction agreement {agreement} using all {summary.denominator} rows."
        )
    first_mismatch = next(
        (row for row in comparison.rows if row.play_style.direction_match is False), None,
    )
    first_unknown = next(
        (row for row in comparison.rows
         if row.play_style.prediction is None and row.play_style.model_status != "unavailable"),
        None,
    )
    if first_mismatch is None:
        difference = "First PlayStyle direction mismatch: none."
    else:
        predicted, reason = format_teach_comparison_prediction(first_mismatch.play_style)
        demonstrated = (
            f"{first_mismatch.demonstrated_action} (pause/release)"
            if first_mismatch.is_zero_action else str(first_mismatch.demonstrated_action)
        )
        difference = (
            f"First PlayStyle mismatch: row {first_mismatch.row_number} at "
            f"{first_mismatch.timestamp:.3f}s, {first_mismatch.source_category}; "
            f"demonstrated {demonstrated}, predicted {predicted} "
            f"({format_teach_comparison_reason(reason)})."
        )
    if first_unknown is None:
        refusal = "First PlayStyle refusal: none."
    else:
        refusal = (
            f"First PlayStyle unknown: row {first_unknown.row_number} at "
            f"{first_unknown.timestamp:.3f}s, {first_unknown.source_category}; "
            f"reason {format_teach_comparison_reason(first_unknown.play_style.reason_code)}."
        )
    temporal_status = comparison.temporal_status
    if temporal_status == "unavailable":
        state = "Temporal model unavailable because no pre-round temporal model was trained."
    else:
        state = "Temporal model ready; time gaps and source changes reset its observer."
    return "\n".join((first, difference + " " + refusal, state + " Zero is an explicit pause/release; unknown is not zero."))


@_thread_dpi_scoped_main
def main(argv=None, *, _dpi_context_active=False):
    startup_options = parse_startup_options(argv)
    ui_test_screen2 = startup_options.ui_test_screen2
    if sys.platform != "win32":
        raise SystemExit("Scope preview requires Windows")
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog, filedialog
    from tkinter import font as tkfont
    from shadowplayer_worker.app import display_language as language
    from shadowplayer_worker.app import display_language_ui as language_ui
    from shadowplayer_worker.app.display_choices import bind_display_choices
    from PIL import ImageTk, Image
    from shadowplayer_worker.providers.ai_request_preview import (
        REVIEW_ERROR, RequestReviewError, ReviewEpoch, build_request_review, review_ai_request,
    )
    from shadowplayer_worker.providers.ai_assist import (
        HistoricalReviewFailure, HistoricalReviewFailureCode,
        MultimodalClient, ProviderConfig, ProviderError, ReviewLedger,
        PROVIDER_LABELS, OPENROUTER_FREE_LABEL, add_accepted_action_label, provider_defaults,
        default_model_selection, model_selection_display, model_selection_value,
        historical_review_failure_message, provider_supports_vision,
    )
    from shadowplayer_worker.learning.play_style import PlayStyle
    from shadowplayer_worker.perception.numeric_selection import (
        comparison_holdout_for_selection, format_numeric_selection_preview,
        make_comparison_holdout_from_dataset, prepare_numeric_selection,
    )
    from shadowplayer_worker.learning.learning_package import (
        SOURCE_CATEGORIES, load_learning_project,
        prepare_learning_bundle_preview, prepare_multi_visual_bundle_preview,
        prepare_package_preview, prepare_review_provenance_preview,
        save_package_preview,
    )
    from shadowplayer_worker.learning.learning_review import (
        aggregate_source_categories, append_reviewed_ai_example,
        can_append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
    )
    from shadowplayer_worker.teaching.teach_rounds import (
        MAX_REVISION as MAX_TEACH_ROUND_REVISION, RoundState,
        commit_round_append, prepare_round_append, undo_round_append,
    )
    from shadowplayer_worker.teaching.teach_comparison import (
        TeachComparisonCancelled, compare_teach_round,
    )
    from shadowplayer_worker.learning.learning_comparison import compare_learning_data
    from shadowplayer_worker.learning.learning_comparison_package import (
        load_comparison, prepare_comparison_preview, save_comparison_preview,
    )
    from shadowplayer_worker.app.learning_comparison_ui import (
        HUMAN_SOURCE_CATEGORIES, build_comparison_dataset, comparison_holdout_error,
        format_comparison_package_preview, format_comparison_report,
        summarize_comparison_dataset,
    )
    from shadowplayer_worker.app.source_imitation_ui import (
        SOURCE_LABELS, SourceImitationSession, format_source_policy_preview,
        make_source_policy_binding, prepare_source_policy_preview,
        source_policy_status_text,
    )
    from shadowplayer_worker.providers.historical_review import (
        HISTORICAL_REVIEW_PURPOSE, HistoricalRequestPermit,
        HistoricalRequestSnapshot, HistoricalReviewPlan, HistoricalWaitSelection,
        build_historical_comparison, compare_historical_variants,
        format_historical_comparison, prepare_historical_review,
        validate_historical_adoption_reason, validate_historical_suggestion,
    )
    from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
    from shadowplayer_worker.perception.scope_reading import (
        NumericReadingSession, ScopeMaskIntersectionError, StaleNumericReading,
        format_numeric_reading_history,
        prepare_masked_png, review_scope_reading_scene, summarize_frame_changes,
        verify_scope_reading, verify_signal_review_evidence,
    )
    from shadowplayer_worker.perception.bar_measurement import (
        BarRefusal, calibrate as calibrate_bar,
        measure as measure_bar, sample_bar,
    )
    from shadowplayer_worker.perception import observation_locator as locator
    from shadowplayer_worker.devices.human_input import format_quality_summary
    from shadowplayer_worker.devices.input_devices import InputDeviceSession, JOYSTICK_SOURCES
    from shadowplayer_worker.app.learning_workspace_ui import LearningWorkspacePanel
    from shadowplayer_worker.app.preview_polling import SingleCallbackLoop, discard_dimension_mismatch
    from shadowplayer_worker.teaching.visual_teaching_runtime import (
        VisualTeachingFrameLedger, VisualTeachingProject,
        format_visual_prediction, resolve_visual_action,
    )
    from shadowplayer_worker.teaching.visual_teaching import MIN_PREDICTION_SUPPORT, VisualPrediction, visual_examples_to_dict
    from shadowplayer_worker.teaching.visual_teaching_session import group_visual_examples
    from shadowplayer_worker.teaching.visual_teaching_session import validate_confirmed_label
    from shadowplayer_worker.app import visual_frame_search_ui as frame_search_ui
    from shadowplayer_worker.app.window_action_ui import OneDirectionActionPanel
    from shadowplayer_worker.devices.window_action import Direction, WindowActionGate
    from shadowplayer_worker.devices.window_action_win32 import Win32WindowActionAdapter
    from shadowplayer_worker.practice.visual_play import main as create_embedded_play
    from shadowplayer_worker.privacy.privacy_notice import (
        LEGAL_LINKS, NOTICE_LAST_UPDATED, NOTICE_VERSION, complete_notice_decision,
        invalidate_notice_decision, notice_acceptance_path, notice_dialog_geometry,
        notice_is_current, scaled_font_size,
    )
    from shadowplayer_worker.app.privacy_notice_ui import (
        build_settings_data_summary, open_about_dialog, run_startup_notice,
    )

    language.select("en-US")
    initial_language_selection_serial = language.selection_serial()
    notice_path = notice_acceptance_path()
    notice_storage_warning = False
    if not notice_is_current(notice_path):
        accepted, remember_notice = run_startup_notice(tk, ttk, webbrowser.open)
        if not accepted:
            return 0
        decision = complete_notice_decision(notice_path, True, remember_notice)
        notice_storage_warning = remember_notice and not decision.persistence_succeeded

    preferences_file = None if ui_test_screen2 else app_preferences_path()
    persisted_language = load_saved_display_language(preferences_file)
    _apply_saved_startup_language(
        language, initial_language_selection_serial, persisted_language,
    )

    region_enabled = _dpi_context_active is True
    api = Windows()
    root = tk.Tk()
    language_controller = language_ui.install(root)
    messagebox = language_ui.localized_dialogs(messagebox)
    simpledialog = language_ui.localized_dialogs(simpledialog)
    filedialog = language_ui.localized_dialogs(filedialog)
    if ui_test_screen2:
        root.withdraw()
    window_title, window_geometry = window_presentation(ui_test_screen2)
    root.title(window_title)
    root.geometry(window_geometry)
    root.minsize(1180, 760)
    root.configure(background="#000000")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Shell.TFrame", background="#000000")
    style.configure("Panel.TFrame", background="#0D0D0D")
    style.configure("Raised.TFrame", background="#111516")
    style.configure("TLabel", background="#0D0D0D", foreground="#A3B4B7")
    style.configure("Title.TLabel", background="#0D0D0D", foreground="#FFFFFF",
                    font=("Segoe UI", 17, "bold"))
    style.configure("Section.TLabel", background="#0D0D0D", foreground="#FFFFFF",
                    font=("Segoe UI", 10, "bold"))
    style.configure("Muted.TLabel", background="#0D0D0D", foreground="#A3B4B7")
    style.configure("TButton", background="#111516", foreground="#FFFFFF", padding=(9, 6))
    style.map("TButton", background=[("active", "#315778"), ("disabled", "#111516")],
              foreground=[("disabled", "#78888B")])
    style.configure("Accent.TButton", background="#005F67", foreground="#FFFFFF",
                    padding=(11, 7), font=("Segoe UI", 9, "bold"))
    style.map("Accent.TButton", background=[("active", "#08727A"), ("disabled", "#111516")],
              foreground=[("disabled", "#78888B")])
    style.configure("TCheckbutton", background="#0D0D0D", foreground="#C6D3DF")
    style.map("TCheckbutton", background=[("active", "#0D0D0D")])

    icon_dir = Path(__file__).resolve().parents[1] / "assets"
    icon_png = icon_dir / "shadowplayer-app-icon.png"
    icon_ico = icon_dir / "shadowplayer-app-icon.ico"
    try:
        root.iconbitmap(str(icon_ico))
    except tk.TclError:
        pass
    home_icon_photo = None
    try:
        with Image.open(icon_png) as icon_image:
            icon_image = icon_image.convert("RGBA")
            icon_image.thumbnail((46, 46), Image.Resampling.LANCZOS)
            home_icon_photo = ImageTk.PhotoImage(icon_image)
    except (OSError, ValueError):
        pass

    saved_preferences = load_app_preferences(preferences_file)
    home_panel_mode = tk.StringVar(value=saved_preferences["sidebar_mode"])
    home_storage_consent = tk.BooleanVar(value=saved_preferences["storage_consent"])
    recent_learning_projects = [
        entry for entry in saved_preferences["recent_projects"] if Path(entry["path"]).is_file()
    ]
    active_page = None

    app_shell = ttk.Frame(root, style="Shell.TFrame")
    app_shell.pack(fill="both", expand=True)
    app_shell.columnconfigure(0, weight=0, minsize=220)
    app_shell.columnconfigure(1, weight=1)
    app_shell.rowconfigure(0, weight=1)
    app_sidebar = ttk.Frame(app_shell, style="Panel.TFrame", padding=12)
    app_sidebar.grid(row=0, column=0, sticky="nsew", padx=(10, 6), pady=10)

    app_brand = ttk.Frame(app_sidebar, style="Panel.TFrame")
    app_brand.pack(fill="x", pady=(0, 6))
    if home_icon_photo is not None:
        ttk.Label(app_brand, image=home_icon_photo).pack(side="left", padx=(0, 8))
    ttk.Label(app_brand, text="SHADOWPLAYER", style="Section.TLabel").pack(side="left", anchor="center")
    profile_button = ttk.Button(
        app_sidebar, text="KingsleyHK0323  ↗",
        command=lambda: open_external("https://github.com/KingsleyHK0323"),
    )
    profile_button.pack(fill="x", pady=(0, 20))
    ttk.Label(app_sidebar, text="PAGES", style="Muted.TLabel").pack(anchor="w", pady=(0, 5))
    app_nav_buttons = {}
    for page, label in APP_PAGE_LABELS.items():
        button = ttk.Button(
            app_sidebar, text=label, style="TButton",
            command=lambda selected=page: show_page(selected),
        )
        button.pack(fill="x", pady=2)
        app_nav_buttons[page] = button
    app_settings_button = ttk.Button(
        app_sidebar, text="Settings", command=lambda: open_settings(),
    )
    app_settings_button.pack(side="bottom", fill="x", pady=(8, 0))

    page_host = ttk.Frame(app_shell, style="Shell.TFrame")
    page_host.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
    page_host.rowconfigure(0, weight=1)
    page_host.columnconfigure(0, weight=1)
    home_page = ttk.Frame(page_host, style="Shell.TFrame")
    monitor_page = ttk.Frame(page_host, style="Shell.TFrame")
    teach_page = ttk.Frame(page_host, style="Shell.TFrame")
    imitate_page = ttk.Frame(page_host, style="Shell.TFrame")
    ai_page = ttk.Frame(page_host, style="Shell.TFrame")
    learning_page = ttk.Frame(page_host, style="Shell.TFrame")
    page_frames = {
        "home": home_page, "monitor": monitor_page, "teach": teach_page,
        "imitate": imitate_page, "ai_assist": ai_page, "learning_data": learning_page,
    }
    for page_frame in page_frames.values():
        page_frame.grid(row=0, column=0, sticky="nsew")

    feature_page_content = {}
    for page, title, subtitle in (
        ("teach", "Teach · Signal Catch", "Learn only from actions delivered to the in-app practice canvas."),
        ("imitate", "Imitate · Signal Catch", "Use the local demonstration model in the in-app practice canvas."),
        ("ai_assist", "AI assist", "Review one explicitly authorized scope; suggestions never control a game."),
        ("learning_data", "Learning data", "Manage the local Signal Catch demonstration and combined model ZIP."),
    ):
        shell = ttk.Frame(page_frames[page], style="Shell.TFrame", padding=18)
        shell.pack(fill="both", expand=True)
        header = ttk.Frame(shell, style="Panel.TFrame", padding=12)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text=subtitle, style="Muted.TLabel").pack(anchor="w", pady=(3, 0))
        content = ttk.Frame(shell, style="Panel.TFrame", padding=14)
        content.pack(fill="both", expand=True)
        feature_page_content[page] = content

    home_shell = ttk.Frame(home_page, style="Shell.TFrame")
    home_shell.pack(fill="both", expand=True, padx=10, pady=10)
    home_shell.columnconfigure(0, weight=72, minsize=660)
    home_shell.columnconfigure(1, weight=28, minsize=290)
    home_shell.rowconfigure(0, weight=1)
    home_center = ttk.Frame(home_shell, style="Panel.TFrame", padding=12)
    home_right = ttk.Frame(home_shell, style="Panel.TFrame", padding=12)
    home_center.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
    home_right.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))

    home_center.columnconfigure(0, weight=0, minsize=160)
    home_center.columnconfigure(1, weight=1)
    home_center.rowconfigure(1, weight=1)
    home_header = ttk.Frame(home_center, style="Panel.TFrame")
    home_header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
    ttk.Label(home_header, text="Home", style="Title.TLabel").pack(side="left", anchor="w")
    ttk.Label(home_header, text="Project overview and local previews",
              style="Muted.TLabel").pack(side="left", padx=(12, 0), anchor="center")
    home_subnav = ttk.Frame(home_center, style="Raised.TFrame", padding=8)
    home_subnav.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
    ttk.Label(home_subnav, text="Home", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
    home_section_heading = tk.StringVar(value="Welcome to ShadowPlayer")
    home_section_copy = tk.StringVar(value="")
    home_section_buttons = {}
    for section, label in HOME_SECTION_LABELS:
        button = ttk.Button(
            home_subnav, text=label,
            command=lambda selected=section: show_home_section(selected),
        )
        button.pack(fill="x", pady=2)
        home_section_buttons[section] = button
    home_body = ttk.Frame(home_center, style="Panel.TFrame", padding=18)
    home_body.grid(row=1, column=1, sticky="nsew")
    home_body.columnconfigure(0, weight=1)
    ttk.Label(home_body, textvariable=home_section_heading, style="Title.TLabel",
              wraplength=650).pack(anchor="w", pady=(2, 12))
    ttk.Label(home_body, textvariable=home_section_copy, wraplength=680,
              justify="left").pack(anchor="w", pady=(0, 20))
    home_monitor_button = ttk.Button(
        home_body, text="Open Game Monitor", style="Accent.TButton",
        command=lambda: show_page("monitor"),
    )
    home_monitor_button.pack(anchor="w", pady=(0, 20))
    home_capability_card = ttk.Frame(home_body, style="Raised.TFrame", padding=12)
    home_capability_card.pack(fill="x", pady=4)
    ttk.Label(home_capability_card, text="SELECTED-WINDOW PREVIEW", style="Section.TLabel").pack(anchor="w")
    ttk.Label(home_capability_card,
              text="Authorize one window before preview. A single direction may be attempted for this window only after separate confirmation.",
              wraplength=650, justify="left").pack(anchor="w", pady=(4, 0))
    home_learning_card = ttk.Frame(home_body, style="Raised.TFrame", padding=12)
    home_learning_card.pack(fill="x", pady=4)
    ttk.Label(home_learning_card, text="LEARNING AND AI", style="Section.TLabel").pack(anchor="w")
    ttk.Label(home_learning_card,
              text="Signal Catch examples and per-request AI review are available in the local preview. External-game training and AI takeover are unavailable.",
              wraplength=650, justify="left").pack(anchor="w", pady=(4, 0))
    ttk.Label(
        home_learning_card,
        text="Open Teach and choose Start Teach to record the in-app Signal Catch canvas. "
             "After a completed round, open Imitate to try the selected model. "
             "Use Learning data to export or load a local ZIP. No external window or AI setup is needed.",
        wraplength=650, justify="left",
    ).pack(anchor="w", pady=(4, 6))
    ttk.Button(
        home_learning_card, text="Try Signal Catch", style="Accent.TButton",
        command=lambda: show_page("teach"),
    ).pack(anchor="w")
    home_feedback = tk.StringVar(value="Local app preview · no account or cloud connection required to open Home.")
    if notice_storage_warning:
        home_feedback.set(
            "Notice accepted for this session, but the device decision could not be saved. "
            "The notice will appear again next time."
        )
    ttk.Label(home_center, textvariable=home_feedback, wraplength=760,
              justify="left").grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    ttk.Button(home_right, text="Check update  ↗", command=lambda: open_external(
        "https://github.com/KingsleyHK0323/ShadowPlayer"
    )).pack(fill="x", pady=(0, 6))
    ttk.Button(home_right, text="Star it on GitHub  ↗", command=lambda: open_external(
        "https://github.com/KingsleyHK0323/ShadowPlayer"
    )).pack(fill="x", pady=6)
    ttk.Label(home_right, text="Both buttons open the repository. No update is installed and no star is added automatically.",
              wraplength=260, justify="left").pack(anchor="w", pady=(0, 12))
    ttk.Separator(home_right).pack(fill="x", pady=5)
    home_quick_links = ttk.Frame(home_right, style="Panel.TFrame")
    home_recent_projects = ttk.Frame(home_right, style="Panel.TFrame")
    ttk.Label(home_quick_links, text="QUICK LINKS", style="Section.TLabel").pack(anchor="w", pady=(3, 8))
    for label, url in (
        ("User guide  ↗", "https://kingsleyhk0323.github.io/ShadowPlayer/usage-guide.html"),
        ("Discord  ↗", "https://discord.gg/aaUQVJeCgC"),
        ("Report an issue  ↗", "https://github.com/KingsleyHK0323/ShadowPlayer/issues"),
    ):
        ttk.Button(home_quick_links, text=label, command=lambda address=url: open_external(address)).pack(fill="x", pady=3)
    ttk.Label(home_recent_projects, text="RECENT LEARNING PROJECTS", style="Section.TLabel").pack(anchor="w", pady=(3, 8))
    recent_empty_state = ttk.Label(
        home_recent_projects,
        text="No recent learning projects yet. Load or export a local learning ZIP from Learning data to add one.",
        wraplength=260, justify="left",
    )
    recent_empty_state.pack(anchor="w")
    recent_project_list = ttk.Frame(home_recent_projects, style="Panel.TFrame")
    recent_project_list.pack(fill="x", pady=(8, 0))
    home_panel_mode.trace_add("write", lambda *_args: show_home_panel())

    home_footer = ttk.Frame(home_shell, style="Panel.TFrame", padding=(12, 8))
    home_footer.grid(row=1, column=0, columnspan=2, sticky="ew")
    ttk.Label(home_footer, text="Terms and policies", style="Section.TLabel").pack(side="left", padx=(0, 10))
    for label, url in LEGAL_LINKS:
        ttk.Button(
            home_footer, text=label,
            command=lambda address=url: open_external(address),
        ).pack(side="left", padx=2)

    monitor_scroll_shell = ttk.Frame(monitor_page, style="Shell.TFrame")
    monitor_scroll_shell.pack(fill="both", expand=True)
    monitor_scroll_shell.rowconfigure(0, weight=1)
    monitor_scroll_shell.columnconfigure(0, weight=1)
    monitor_scroll_canvas = tk.Canvas(
        monitor_scroll_shell, bg="#000000", highlightthickness=0,
        xscrollincrement=24, yscrollincrement=24,
    )
    monitor_scroll_canvas.grid(row=0, column=0, sticky="nsew")
    monitor_horizontal_scroll = ttk.Scrollbar(
        monitor_scroll_shell, orient="horizontal", command=monitor_scroll_canvas.xview,
    )
    monitor_horizontal_scroll.grid(row=1, column=0, sticky="ew")
    monitor_vertical_scroll = ttk.Scrollbar(
        monitor_scroll_shell, orient="vertical", command=monitor_scroll_canvas.yview,
    )
    monitor_vertical_scroll.grid(row=0, column=1, sticky="ns")
    monitor_scroll_canvas.configure(
        xscrollcommand=monitor_horizontal_scroll.set,
        yscrollcommand=monitor_vertical_scroll.set,
    )
    monitor_content = ttk.Frame(monitor_scroll_canvas, style="Shell.TFrame")
    monitor_scroll_window = monitor_scroll_canvas.create_window(
        (0, 0), window=monitor_content, anchor="nw",
    )
    monitor_content.bind(
        "<Configure>",
        lambda _event: monitor_scroll_canvas.configure(
            scrollregion=monitor_scroll_canvas.bbox("all"),
        ),
    )
    outer = ttk.Frame(monitor_content, style="Shell.TFrame")
    outer.pack(fill="both", expand=True, padx=10, pady=(10, 0))
    outer.columnconfigure(0, weight=15, minsize=220)
    outer.columnconfigure(1, weight=62, minsize=660)
    outer.columnconfigure(2, weight=23, minsize=290)
    outer.rowconfigure(0, weight=1)
    left = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    center = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    right = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
    center.grid(row=0, column=1, sticky="nsew", padx=6, pady=(0, 8))
    right.grid(row=0, column=2, sticky="nsew", padx=(6, 0), pady=(0, 8))

    target_panel = ttk.Frame(left, style="Panel.TFrame")
    target_panel.pack(fill="x")
    ttk.Label(target_panel, text="AUTHORIZED WINDOW", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
    picker = ttk.Combobox(target_panel, state="readonly", width=26)
    picker.pack(fill="x", pady=(0, 7))
    target_buttons = ttk.Frame(target_panel, style="Panel.TFrame")
    target_buttons.pack(fill="x")
    ttk.Button(target_buttons, text="Refresh list", command=lambda: refresh()).pack(fill="x", pady=2)
    allow_target_button = ttk.Button(
        target_buttons, text="Allow selected window", style="Accent.TButton",
        command=lambda: allow(), state="disabled" if ui_test_screen2 else "normal",
    )
    allow_target_button.pack(fill="x", pady=2)
    practice_button = ttk.Button(
        target_buttons, text="First-party Practice…",
        command=lambda: open_first_party_practice(),
        state="disabled" if ui_test_screen2 else "normal",
    )
    practice_button.pack(fill="x", pady=2)
    ttk.Button(target_buttons, text="Privacy & data use…",
               command=lambda: open_about()).pack(fill="x", pady=2)
    ttk.Label(target_panel, text="Capture is limited to this window's client area. Select and allow it before monitoring.",
              wraplength=190, justify="left").pack(anchor="w", pady=(7, 0))

    visual_source_vars = {
        source: tk.BooleanVar(master=root, value=False)
        for source in ("keyboard", "mouse", "controller")
    }
    visual_action_source = tk.StringVar(master=root, value="No action")
    visual_alignment_context = None
    visual_teach_consent = tk.BooleanVar(master=root, value=False)
    visual_label_text = tk.StringVar(master=root, value="")
    visual_project_var = tk.StringVar(master=root, value="Visual project 1")
    visual_prediction_text = tk.StringVar(master=root, value="No visual prediction. Select an authorized region.")
    visual_prediction_token = None
    visual_prediction = None
    visual_prediction_binding = None
    one_direction_action_panel = None
    one_direction_focus_handoff = [False]
    one_direction_clear_message = [None]
    one_direction_clear_result = [None]
    one_direction_buttons = {}
    one_direction_keyboard_button = None
    one_direction_status = tk.StringVar(
        master=root, value="Authorize a window and pause a current frame before choosing a direction."
    )
    visual_project_status = tk.StringVar(master=root, value="No visual examples recorded.")
    visual_region_status = tk.StringVar(master=root, value="No visual region selected.")
    screen_review_status = tk.StringVar(
        master=root, value="No screen review. Select up to eight fitted projects explicitly."
    )
    screen_review_bounds_text = tk.StringVar(
        master=root, value="No pixel bounds are confirmed. Preview selected project bounds first."
    )
    screen_review_confirmed = tk.BooleanVar(master=root, value=False)
    frame_search_label_var = tk.StringVar(master=root, value="")
    frame_search_status = tk.StringVar(
        master=root,
        value="Choose one fitted project and a taught label, then search a paused frame.",
    )
    frame_search_coordinator = frame_search_ui.FrameSearchCoordinator()
    frame_search_label_choices = {}
    frame_search_token = None
    frame_search_generation = 0
    frame_search_page_revision = 0
    frame_search_after = None
    frame_search_snapshot = None
    frame_search_frame = None
    frame_search_project = None
    frame_search_model = None
    frame_search_label = None
    frame_search_outcome = None
    frame_search_shutdown = False
    visual_scope_generation = 0
    visual_scope_time_origin = None
    visual_frame_captured_at_ms = None
    visual_frame_captured_at_monotonic = None
    visual_scope_revision = 0
    visual_frame_id = 0
    visual_region_frame_id = None
    visual_region_generation = None
    visual_scope_mode = None
    visual_region_mode = False
    visual_pressed_keys = set()
    visual_keyboard_focus = False
    visual_controller_session = None
    visual_controller_after = None
    visual_projects = {"Visual project 1": VisualTeachingProject()}
    visual_project_number = 1
    screen_review_plan = None
    screen_review_snapshots = []
    screen_review_appearance_session = None
    screen_review_appearance_scope = object()
    screen_review_last_attempted_frame = None
    screen_review_project_signature = None
    screen_review_projects_by_slot = {}
    screen_review_updating_choices = False
    location_session = locator.LocationSession()
    location_views = {}
    location_display = None
    location_revision = 0
    ai_location_context = None
    visual_export_tree = None
    visual_export_selection_status = tk.StringVar(
        master=root, value="No visual projects selected for the next general ZIP export.",
    )
    visual_project = visual_projects[visual_project_var.get()]
    visual_frame_ledger = VisualTeachingFrameLedger()
    visual_evaluation_job = None

    source_controls = ttk.Frame(left, style="Panel.TFrame")
    source_controls.pack(side="bottom", fill="x", pady=(10, 0))
    source_toggle = ttk.Button(source_controls, text="Input sources  ▾",
                               command=lambda: toggle_sources())
    source_toggle.pack(fill="x", pady=(0, 6))
    source_body = ttk.Frame(source_controls, style="Raised.TFrame", padding=8)
    source_body.pack(fill="x")
    ttk.Label(
        source_body,
        text=("Select allowed sources for this session. Click the preview to focus local teaching keys. "
              "Keyboard arrows / A-D label left or right; Space / Down labels neutral. "
              "No keys are read outside this app."),
        wraplength=185, justify="left",
    ).pack(anchor="w", pady=(0, 5))
    for label, value in (("Keyboard · preview keys", "keyboard"),
                         ("Mouse · in-app action buttons", "mouse"),
                         ("Controller · WinMM slot 0 X/buttons", "controller")):
        ttk.Checkbutton(
            source_body, text=label, variable=visual_source_vars[value],
            command=lambda source=value: visual_input_source_changed(source),
        ).pack(anchor="w")

    center_header = ttk.Frame(center, style="Panel.TFrame")
    center_header.pack(fill="x")
    ttk.Label(center_header, text="Game Monitor", style="Title.TLabel").pack(side="left", anchor="w")
    live_badge = tk.StringVar(value="●  PREVIEW STOPPED")
    ttk.Label(center_header, textvariable=live_badge, foreground="#E7BD70").pack(side="right", anchor="e")
    ttk.Label(center, text="Selected-window observation · one direction only after separate confirmation",
              style="Muted.TLabel").pack(anchor="w", pady=(2, 10))
    preview_toolbar = ttk.Frame(center, style="Panel.TFrame")
    preview_toolbar.pack(fill="x", pady=(0, 8))
    preview_start_button = ttk.Button(preview_toolbar, text="Start preview", style="Accent.TButton",
                                      command=lambda: start_monitoring())
    preview_start_button.pack(side="left", padx=(0, 5))
    preview_pause_button = ttk.Button(preview_toolbar, text="Pause", command=lambda: pause_monitoring())
    preview_pause_button.pack(side="left", padx=5)
    preview_stop_button = ttk.Button(preview_toolbar, text="Stop and revoke", command=lambda: clear())
    preview_stop_button.pack(side="left", padx=5)
    one_direction_panel_frame = ttk.LabelFrame(
        center, text="One-time selected-window direction", padding=7,
    )
    one_direction_panel_frame.pack(fill="x", pady=(0, 8))
    ttk.Label(
        one_direction_panel_frame,
        text=("Each choice is one attempt for the selected window. "
              "Capture and AI access stop before the attempt."),
        wraplength=620, justify="left", style="Muted.TLabel",
    ).pack(anchor="w", fill="x", pady=(0, 4))
    one_direction_manual_row = ttk.Frame(one_direction_panel_frame)
    one_direction_manual_row.pack(fill="x")
    for direction_label in ("Up", "Down", "Left", "Right"):
        one_direction_buttons[direction_label] = ttk.Button(
            one_direction_manual_row, text=direction_label,
            command=lambda value=direction_label: prepare_selected_window_direction(value),
            state="disabled",
        )
        one_direction_buttons[direction_label].pack(side="left", expand=True, fill="x", padx=2)
    one_direction_keyboard_button = ttk.Button(
        one_direction_panel_frame, text="Use keyboard suggestion",
        command=lambda: prepare_selected_window_direction("keyboard"), state="disabled",
    )
    one_direction_keyboard_button.pack(fill="x", pady=(4, 0))
    ttk.Label(
        one_direction_panel_frame, textvariable=one_direction_status,
        wraplength=620, justify="left",
    ).pack(anchor="w", fill="x", pady=(4, 0))
    local_change_panel = ttk.LabelFrame(
        center, text="Local-only frame comparison", padding=7,
    )
    local_change_panel.pack(fill="x", pady=(0, 8))
    local_change_intro = ttk.Label(
        local_change_panel,
        text=("Compare two frames already captured under this same selected-window authorization. "
              "This uses no new capture, sends nothing, and infers no action."),
        wraplength=620, justify="left", style="Muted.TLabel",
    )
    local_change_intro.pack(anchor="w", fill="x", pady=(0, 5))
    local_change_actions = ttk.Frame(local_change_panel)
    local_change_actions.pack(fill="x")
    local_change_save_button = ttk.Button(
        local_change_actions, text="Use current frame as reference",
        command=lambda: save_local_change_reference(), state="disabled",
    )
    local_change_save_button.pack(side="left", padx=(0, 4))
    local_change_compare_button = ttk.Button(
        local_change_actions, text="Compare current with reference",
        command=lambda: compare_local_change_reference(), state="disabled",
    )
    local_change_compare_button.pack(side="left", padx=4)
    local_change_clear_button = ttk.Button(
        local_change_actions, text="Clear", command=lambda: clear_local_change_reference(),
        state="disabled",
    )
    local_change_clear_button.pack(side="left", padx=4)
    local_change_details_button = ttk.Button(
        local_change_actions, text="Show comparison details",
        command=lambda: toggle_local_change_details(), state="disabled",
    )
    local_change_details_button.pack(side="right", padx=(4, 0))
    local_change_status = tk.StringVar(
        master=root,
        value=("No local reference. Save an already captured frame, then compare a later frame "
               "from the same authorized window."),
    )
    ttk.Label(
        local_change_panel, textvariable=local_change_status,
        wraplength=620, justify="left",
    ).pack(anchor="w", fill="x", pady=(5, 2))
    local_change_details_frame = ttk.Frame(local_change_panel)
    local_change_details_text = tk.Text(
        local_change_details_frame, height=4, wrap="word", state="disabled",
    )
    local_change_details_scroll = ttk.Scrollbar(
        local_change_details_frame, orient="vertical",
        command=local_change_details_text.yview,
    )
    local_change_details_text.configure(yscrollcommand=local_change_details_scroll.set)
    local_change_details_text.pack(side="left", fill="both", expand=True)
    local_change_details_scroll.pack(side="right", fill="y")
    local_change_details_frame.pack_forget()
    bar_measurement_toggle = ttk.Button(
        center, text="Measure bar fill…", takefocus=True,
        command=lambda: toggle_bar_measurement_panel(),
    )
    bar_measurement_toggle.pack(fill="x", pady=(0, 8))
    bar_measurement_panel = ttk.LabelFrame(
        center, text="Local bar measurement", padding=7,
    )
    bar_measurement_intro = ttk.Label(
        bar_measurement_panel,
        text=("Use only the currently retained selected-window image while preview updates are paused. "
              "This is a static snapshot, not a live reading. No new capture, AI request, input, or saved data is used. "
              "Single-frame screen selection cannot be compared across captures."),
        wraplength=620, justify="left", style="Muted.TLabel",
    )
    bar_measurement_intro.pack(anchor="w", fill="x", pady=(0, 5))
    bar_direction_var = tk.StringVar(master=root, value="")
    bar_direction_box = ttk.Combobox(
        bar_measurement_panel, textvariable=bar_direction_var,
        values=("Left to right", "Right to left", "Top to bottom", "Bottom to top"),
        state="readonly", width=24, takefocus=True,
    )
    bind_display_choices(bar_direction_box, bar_direction_var)
    ttk.Label(bar_measurement_panel, text="Fill starts at:").pack(anchor="w")
    bar_direction_box.pack(anchor="w", fill="x", pady=(1, 5))
    bar_geometry = ttk.Frame(bar_measurement_panel)
    bar_geometry.pack(fill="x", pady=(0, 4))
    bar_x_var = tk.StringVar(master=root, value="")
    bar_y_var = tk.StringVar(master=root, value="")
    bar_width_var = tk.StringVar(master=root, value="")
    bar_height_var = tk.StringVar(master=root, value="")
    bar_coordinate_entries = {}
    for row, pairs in enumerate((("X", bar_x_var), ("Y", bar_y_var),
                                 ("Width", bar_width_var), ("Height", bar_height_var))):
        label, variable = pairs
        column = (row % 2) * 2
        grid_row = row // 2
        ttk.Label(bar_geometry, text=label + ":").grid(
            row=grid_row, column=column, sticky="w", padx=(0, 3), pady=2,
        )
        entry = ttk.Entry(
            bar_geometry, textvariable=variable, width=8, takefocus=True,
        )
        entry.grid(row=grid_row, column=column + 1, sticky="ew", padx=(0, 9), pady=2)
        bar_coordinate_entries[label.lower()] = entry
    bar_geometry.columnconfigure(1, weight=1)
    bar_geometry.columnconfigure(3, weight=1)
    bar_measurement_actions = ttk.Frame(bar_measurement_panel)
    bar_measurement_actions.pack(fill="x", pady=(2, 3))
    bar_select_button = ttk.Button(
        bar_measurement_actions, text="Draw inner rectangle", takefocus=True,
        command=lambda: begin_bar_measurement_selection(), state="disabled",
    )
    bar_select_button.grid(row=0, column=0, sticky="ew", padx=(0, 3), pady=2)
    bar_apply_button = ttk.Button(
        bar_measurement_actions, text="Apply X / Y / Width / Height", takefocus=True,
        command=lambda: apply_bar_measurement_rectangle(), state="disabled",
    )
    bar_apply_button.grid(row=0, column=1, sticky="ew", padx=(3, 0), pady=2)
    bar_sample_button = ttk.Button(
        bar_measurement_actions, text="Sample endpoint colors", takefocus=True,
        command=lambda: sample_current_bar(), state="disabled",
    )
    bar_sample_button.grid(row=1, column=0, sticky="ew", padx=(0, 3), pady=2)
    bar_calibrate_button = ttk.Button(
        bar_measurement_actions, text="Confirm colors and calibrate", takefocus=True,
        command=lambda: confirm_bar_colors_and_calibrate(), state="disabled",
    )
    bar_calibrate_button.grid(row=1, column=1, sticky="ew", padx=(3, 0), pady=2)
    bar_measure_button = ttk.Button(
        bar_measurement_actions, text="Measure current paused frame", takefocus=True,
        command=lambda: measure_current_bar(), state="disabled",
    )
    bar_measure_button.grid(row=2, column=0, columnspan=2, sticky="ew", pady=2)
    bar_clear_button = ttk.Button(
        bar_measurement_actions, text="Clear bar measurement", takefocus=True,
        command=lambda: clear_bar_measurement(), state="disabled",
    )
    bar_clear_button.grid(row=3, column=0, columnspan=2, sticky="ew", pady=2)
    bar_measurement_actions.columnconfigure(0, weight=1)
    bar_measurement_actions.columnconfigure(1, weight=1)
    bar_roles_confirmed = tk.BooleanVar(master=root, value=False)
    bar_roles_check = ttk.Checkbutton(
        bar_measurement_panel,
        text="I confirm the first edge is fill and the last edge is background",
        variable=bar_roles_confirmed, takefocus=True,
    )
    bar_roles_check.pack(anchor="w", fill="x", pady=(2, 4))
    bar_sample_text = tk.StringVar(
        master=root, value="No endpoint colors sampled. Choose a direction and rectangle first.",
    )
    ttk.Label(
        bar_measurement_panel, textvariable=bar_sample_text,
        wraplength=620, justify="left",
    ).pack(anchor="w", fill="x", pady=(1, 3))
    bar_measurement_status = tk.StringVar(
        master=root, value="No bar measurement. Nothing has been captured by this panel.",
    )
    ttk.Label(
        bar_measurement_panel, textvariable=bar_measurement_status,
        wraplength=620, justify="left",
    ).pack(anchor="w", fill="x", pady=(2, 2))
    bar_measurement_panel.pack_forget()
    learning_toolbar = ttk.Frame(center, style="Raised.TFrame", padding=(8, 7))
    learning_toolbar.pack(fill="x", pady=(0, 8))
    visual_toolbar_top = ttk.Frame(learning_toolbar, style="Raised.TFrame")
    visual_toolbar_top.pack(fill="x")
    visual_select_region_button = ttk.Button(
        visual_toolbar_top, text="Select visible teaching region",
        command=lambda: begin_visual_region_selection(),
    )
    visual_select_region_button.pack(side="left", padx=2)
    visual_start_button = ttk.Button(
        visual_toolbar_top, text="Start teaching", style="Accent.TButton",
        command=lambda: start_visual_teaching(),
    )
    visual_start_button.pack(side="left", padx=2)
    visual_pause_button = ttk.Button(
        visual_toolbar_top, text="Pause", command=lambda: pause_visual_teaching(),
    )
    visual_pause_button.pack(side="left", padx=2)
    visual_stop_button = ttk.Button(
        visual_toolbar_top, text="Stop", command=lambda: stop_visual_teaching_from_button(),
    )
    visual_stop_button.pack(side="left", padx=2)
    visual_toolbar_second = ttk.Frame(learning_toolbar, style="Raised.TFrame")
    visual_toolbar_second.pack(fill="x", pady=(5, 0))
    visual_toolbar_record_row = ttk.Frame(visual_toolbar_second, style="Raised.TFrame")
    visual_toolbar_record_row.pack(fill="x")
    ttk.Label(visual_toolbar_record_row, text="Confirmed label").pack(side="left", padx=(2, 4))
    visual_label_entry = ttk.Entry(visual_toolbar_record_row, textvariable=visual_label_text, width=16)
    visual_label_entry.pack(side="left", padx=(0, 5))
    visual_record_button = ttk.Button(
        visual_toolbar_record_row, text="Record shown example",
        state="disabled",
        command=lambda: capture_visual_example(),
    )
    visual_record_button.pack(side="left", padx=2)
    visual_mouse_record_row = ttk.Frame(visual_toolbar_second, style="Raised.TFrame")
    visual_mouse_record_row.pack(fill="x", pady=(3, 0))
    ttk.Label(visual_mouse_record_row, text="Record mouse example").pack(side="left", padx=(2, 5))
    visual_mouse_left_button = ttk.Button(
        visual_mouse_record_row, text="Left", width=7, state="disabled",
        command=lambda: capture_visual_example(mouse_action=-1.0),
    )
    visual_mouse_left_button.pack(side="left", padx=2)
    visual_mouse_stop_button = ttk.Button(
        visual_mouse_record_row, text="Stop 0", width=8, state="disabled",
        command=lambda: capture_visual_example(mouse_action=0.0),
    )
    visual_mouse_stop_button.pack(side="left", padx=2)
    visual_mouse_right_button = ttk.Button(
        visual_mouse_record_row, text="Right", width=7, state="disabled",
        command=lambda: capture_visual_example(mouse_action=1.0),
    )
    visual_mouse_right_button.pack(side="left", padx=2)
    visual_toolbar_action_row = ttk.Frame(visual_toolbar_second, style="Raised.TFrame")
    visual_toolbar_action_row.pack(fill="x", pady=(4, 0))
    visual_predict_button = ttk.Button(
        visual_toolbar_action_row, text="Preview label / unknown",
        command=lambda: predict_visual_example(),
    )
    visual_predict_button.pack(side="left", padx=(2, 6))
    ttk.Label(visual_toolbar_action_row, text="Action source").pack(side="left", padx=(4, 3))
    visual_action_source_combo = ttk.Combobox(
        visual_toolbar_action_row, textvariable=visual_action_source,
        values=("No action", "Keyboard", "Mouse", "Controller"),
        state="readonly", width=12,
    )
    bind_display_choices(visual_action_source_combo, visual_action_source)
    visual_action_source_combo.pack(side="left", padx=2)
    visual_toolbar_consent = ttk.Frame(learning_toolbar, style="Raised.TFrame")
    visual_toolbar_consent.pack(fill="x", pady=(5, 0))
    ttk.Checkbutton(
        visual_toolbar_consent,
        text="Allow teaching this selected visual region during this session",
        variable=visual_teach_consent,
        command=lambda: visual_consent_changed(),
    ).pack(anchor="w", fill="x", padx=2)
    ttk.Label(
        visual_toolbar_consent,
        text=("Stores reduced numeric features (24×16 brightness and 6×4 colour values), confirmed labels, "
              "relative milliseconds, and action/source categories. These values may still reveal details "
              "of the selected area. Source images, window titles, paths, API keys, and device IDs are not stored. "
              "Start teaching on a selected window starts continuous preview if it is paused; one-shot display "
              "selection can record only one example per selection."),
        wraplength=640, justify="left", style="Muted.TLabel",
    ).pack(anchor="w", padx=(24, 2), pady=(2, 4))
    visual_toolbar_actions = ttk.Frame(learning_toolbar, style="Raised.TFrame")
    visual_toolbar_actions.pack(fill="x", pady=(4, 0))
    ttk.Label(visual_toolbar_actions, text="Explicit mouse action:").pack(side="left", padx=(2, 5))
    ttk.Button(visual_toolbar_actions, text="← Left", width=9,
               command=lambda: set_visual_action(-1.0, "mouse")).pack(side="left", padx=2)
    ttk.Button(visual_toolbar_actions, text="Stop 0", width=9,
               command=lambda: set_visual_action(0.0, "mouse")).pack(side="left", padx=2)
    ttk.Button(visual_toolbar_actions, text="Right →", width=9,
               command=lambda: set_visual_action(1.0, "mouse")).pack(side="left", padx=2)
    ttk.Button(visual_toolbar_actions, text="Mark controller on this image",
               command=lambda: mark_visual_controller_frame()).pack(side="left", padx=2)
    ttk.Button(visual_toolbar_actions, text="Privacy & data use…",
               command=lambda: open_about()).pack(side="right", padx=2)
    ttk.Label(center, textvariable=visual_region_status, style="Muted.TLabel",
              wraplength=700, justify="left").pack(anchor="w", pady=(0, 2))
    ttk.Label(center, textvariable=visual_prediction_text,
              wraplength=700, justify="left").pack(anchor="w", pady=(0, 4))
    toolbar_top = ttk.Frame(center, style="Panel.TFrame")
    toolbar_top.pack(fill="x", pady=(0, 4))
    toolbar_bottom = ttk.Frame(center, style="Panel.TFrame")
    toolbar_bottom.pack(fill="x", pady=(0, 4))
    numeric_reading_opt_in = tk.BooleanVar(value=False)
    numeric_history_text = tk.StringVar(value="")
    scene_category_history_opt_in = tk.BooleanVar(value=False)
    scene_category_history_text = tk.StringVar(value="")
    vision_scope_reviewed = tk.BooleanVar(value=False)
    vision_scope_review_check = ttk.Checkbutton(
        toolbar_bottom,
        text="I reviewed this selected image and its blacked-out exclusions; allow one vision request",
        variable=vision_scope_reviewed,
    )
    vision_scope_review_check.pack(side="left", anchor="w")
    canvas = tk.Canvas(center, width=720, height=420, takefocus=True,
                       bg="#111516", highlightthickness=1,
                       highlightbackground="#315778")
    canvas.pack(fill="both", expand=True, pady=6)
    offsets = ttk.Frame(center, style="Panel.TFrame")
    offsets.pack(fill="x", pady=(3, 0))
    ttk.Label(offsets, text="Exact crop origin in preview (px):").pack(side="left")
    offset_x = tk.StringVar(value="0")
    offset_y = tk.StringVar(value="0")
    offset_x_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_x)
    offset_x_box.pack(side="left", padx=(6, 2))
    offset_y_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_y)
    offset_y_box.pack(side="left", padx=2)
    status = tk.StringVar(value="Choose a window, then allow it to capture.")
    ttk.Label(center, textvariable=status, wraplength=720, justify="left").pack(anchor="w", pady=(5, 0))

    def make_location_panel(parent, key, *, selector=False):
        panel = ttk.Labelframe(parent, text="Locate a result on the frame", padding=5)
        panel.columnconfigure(0, weight=1)
        message = tk.StringVar(master=root, value="Select a reviewed result to locate it.")
        view = {"panel": panel, "message": message, "rows": (), "selector": None}
        location_views[key] = view
        if selector:
            choice = ttk.Combobox(panel, state="readonly", width=24)
            choice.grid(row=0, column=0, sticky="ew", pady=2)
            choice.bind("<<ComboboxSelected>>", lambda _event: clear_location_preview())
            view["selector"] = choice
        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.grid(row=1, column=0, sticky="ew")
        ttk.Button(actions, text="Locate on frame",
                   command=lambda: open_location_preview(key)).pack(side="left", padx=(0, 4))
        ttk.Button(actions, text="Close preview",
                   command=lambda: clear_location_preview()).pack(side="left")
        ttk.Label(panel, textvariable=message, wraplength=440, justify="left").grid(
            row=2, column=0, sticky="ew", pady=3,
        )
        picture = ttk.Label(panel, anchor="center")
        picture.grid(row=3, column=0, sticky="ew")
        view["picture"] = picture
        return panel

    screen_review_panel = ttk.Labelframe(
        center, text="Review taught regions in the current frame", padding=6,
    )
    screen_review_panel.pack(fill="x", pady=(7, 2))
    screen_review_panel.columnconfigure(0, weight=1)
    ttk.Label(
        screen_review_panel,
        text=("Select one to eight fitted projects. This reads only their exact pixel regions from the current, "
              "already masked frame. Similarity is not a probability or general OCR. Unknown and conflict "
              "remain unresolved. Pause and check important content when asked. A small color mark may need "
              "a smaller region and new teaching. Nothing is enlarged automatically. No image or feature values are saved."),
        wraplength=700, justify="left",
    ).grid(row=0, column=0, columnspan=3, sticky="ew", padx=3, pady=(0, 4))
    screen_review_project_tree = ttk.Treeview(
        screen_review_panel, columns=("region", "examples", "availability"),
        show="tree headings", height=4, selectmode="extended",
    )
    screen_review_project_tree.heading("#0", text="Visual project slot")
    screen_review_project_tree.column("#0", width=140, anchor="w", stretch=False)
    for name, title, width in (
        ("region", "Normalized region", 230),
        ("examples", "Examples", 75),
        ("availability", "Review status", 180),
    ):
        screen_review_project_tree.heading(name, text=title)
        screen_review_project_tree.column(name, width=width, anchor="w", stretch=name != "examples")
    screen_review_project_scroll = ttk.Scrollbar(
        screen_review_panel, orient="vertical", command=screen_review_project_tree.yview,
    )
    screen_review_project_xscroll = ttk.Scrollbar(
        screen_review_panel, orient="horizontal", command=screen_review_project_tree.xview,
    )
    screen_review_project_tree.configure(
        yscrollcommand=screen_review_project_scroll.set,
        xscrollcommand=screen_review_project_xscroll.set,
    )
    screen_review_project_tree.grid(row=1, column=0, sticky="nsew")
    screen_review_project_scroll.grid(row=1, column=1, sticky="ns")
    screen_review_project_xscroll.grid(row=2, column=0, sticky="ew")
    ttk.Label(
        screen_review_panel, textvariable=screen_review_bounds_text,
        wraplength=700, justify="left",
    ).grid(row=3, column=0, columnspan=3, sticky="ew", padx=3, pady=(4, 2))
    screen_review_consent_check = ttk.Checkbutton(
        screen_review_panel,
        text="I allow one local review of this retained frame and its exact pixel bounds.",
        variable=screen_review_confirmed,
    )
    screen_review_consent_check.grid(row=4, column=0, columnspan=3, sticky="w", padx=3, pady=2)
    screen_review_actions = ttk.Frame(screen_review_panel, style="Panel.TFrame")
    screen_review_actions.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(2, 3))
    screen_review_preview_button = ttk.Button(
        screen_review_actions, text="Preview selected pixel bounds…",
        command=lambda: preview_screen_review_regions(), state="disabled",
    )
    screen_review_preview_button.pack(side="left", padx=(0, 5))
    screen_review_run_button = ttk.Button(
        screen_review_actions, text="Review this frame once",
        command=lambda: review_screen_frame_once(), state="disabled",
    )
    screen_review_run_button.pack(side="left", padx=5)
    screen_review_clear_button = ttk.Button(
        screen_review_actions, text="Clear review",
        command=lambda: invalidate_screen_review(
            "Screen review results and pending bounds were cleared.", clear_selection=False,
        ), state="disabled",
    )
    screen_review_clear_button.pack(side="left", padx=5)
    ttk.Label(
        screen_review_panel, textvariable=screen_review_status,
        wraplength=700, justify="left",
    ).grid(row=6, column=0, columnspan=3, sticky="ew", padx=3, pady=(2, 4))
    screen_review_result_frame = ttk.Frame(screen_review_panel, style="Panel.TFrame")
    screen_review_result_frame.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=(2, 0))
    screen_review_result_frame.columnconfigure(0, weight=1)
    screen_review_result_frame.rowconfigure(0, weight=1)
    screen_review_result_tree = ttk.Treeview(
        screen_review_result_frame,
        columns=("region", "status", "support", "distance", "label", "change"),
        show="headings", height=4,
    )
    for name, title, width in (
        ("region", "Project / pixel region", 190),
        ("status", "Review", 105),
        ("support", "Calibrated examples", 120),
        ("distance", "Feature distance", 100),
        ("label", "Confirmed label", 170),
        ("change", "Compared frame", 145),
    ):
        screen_review_result_tree.heading(name, text=title)
        screen_review_result_tree.column(name, width=width, anchor="w", stretch=name in ("label", "region"))
    screen_review_result_scroll = ttk.Scrollbar(
        screen_review_result_frame, orient="vertical", command=screen_review_result_tree.yview,
    )
    screen_review_result_xscroll = ttk.Scrollbar(
        screen_review_result_frame, orient="horizontal", command=screen_review_result_tree.xview,
    )
    screen_review_result_tree.configure(
        yscrollcommand=screen_review_result_scroll.set,
        xscrollcommand=screen_review_result_xscroll.set,
    )
    screen_review_result_tree.grid(row=0, column=0, sticky="nsew")
    screen_review_result_scroll.grid(row=0, column=1, sticky="ns")
    screen_review_result_xscroll.grid(row=1, column=0, sticky="ew")
    screen_location_panel = make_location_panel(screen_review_panel, "screen")
    screen_location_panel.grid(row=8, column=0, columnspan=3, sticky="ew", pady=3)
    screen_review_result_tree.bind("<<TreeviewSelect>>", lambda _event: clear_location_preview())
    frame_search_panel = ttk.Labelframe(
        screen_review_panel, text="Search taught labels on this frame", padding=6,
    )
    frame_search_panel.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(3, 1))
    frame_search_panel.columnconfigure(0, weight=1)
    ttk.Label(
        frame_search_panel,
        text=(
            "Choose one fitted project and one label. Search uses only this paused, "
            "authorized frame with its current masks. It does not capture another frame, "
            "send an image to AI, send input, or change the model."
        ),
        wraplength=700, justify="left",
    ).grid(row=0, column=0, sticky="ew", padx=3, pady=(0, 4))
    frame_search_actions = ttk.Frame(frame_search_panel, style="Panel.TFrame")
    frame_search_actions.grid(row=1, column=0, sticky="ew", pady=(1, 3))
    ttk.Label(frame_search_actions, text="Target label").pack(side="left", padx=(0, 4))
    frame_search_label_combo = ttk.Combobox(
        frame_search_actions, textvariable=frame_search_label_var,
        values=(), state="disabled", width=30,
    )
    frame_search_label_combo.pack(side="left", padx=(0, 5))
    frame_search_run_button = ttk.Button(
        frame_search_actions, text="Search on this frame",
        command=lambda: start_frame_search(), state="disabled",
    )
    frame_search_run_button.pack(side="left", padx=(0, 5))
    frame_search_secondary_actions = ttk.Frame(frame_search_panel, style="Panel.TFrame")
    frame_search_secondary_actions.grid(row=2, column=0, sticky="ew", padx=3, pady=(0, 2))
    frame_search_cancel_button = ttk.Button(
        frame_search_secondary_actions, text="Cancel search",
        command=lambda: cancel_frame_search(), state="disabled",
    )
    frame_search_cancel_button.pack(side="left", padx=(0, 5))
    frame_search_clear_button = ttk.Button(
        frame_search_secondary_actions, text="Clear result",
        command=lambda: clear_frame_search("Search result cleared."), state="disabled",
    )
    frame_search_clear_button.pack(side="left")
    ttk.Label(
        frame_search_panel, textvariable=frame_search_status,
        wraplength=700, justify="left",
    ).grid(row=3, column=0, sticky="ew", padx=3, pady=(1, 0))

    ttk.Label(right, text="CONTROL / LEARNING LOG", style="Section.TLabel").pack(anchor="w")
    ttk.Label(right, text="Live status and review activity", style="Muted.TLabel").pack(anchor="w", pady=(2, 7))
    right_log_frame = ttk.Frame(right, style="Panel.TFrame")
    right_log_frame.pack(fill="both", expand=True)
    log_scroll = ttk.Scrollbar(right_log_frame, orient="vertical")
    log_text_widget = tk.Text(right_log_frame, width=34, height=12, wrap="word", state="disabled",
                              bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
                              relief="flat", padx=8, pady=7, yscrollcommand=log_scroll.set)
    log_text_widget.pack(side="left", fill="both", expand=True)
    log_scroll.configure(command=log_text_widget.yview)
    log_scroll.pack(side="right", fill="y")
    auto_follow = tk.BooleanVar(value=True)
    ttk.Checkbutton(right, text="Auto-follow log (clear to scroll manually)",
                    variable=auto_follow).pack(anchor="w", pady=(5, 9))
    ttk.Separator(right).pack(fill="x", pady=7)
    analysis_text = tk.StringVar(value="No local analysis yet.")
    ttk.Label(right, text="LOCAL ANALYSIS", style="Section.TLabel").pack(anchor="w")
    ttk.Label(right, textvariable=analysis_text, justify="left", wraplength=270).pack(anchor="w", pady=(4, 8))
    ai_text = tk.StringVar(value="")
    ai_config_label = tk.StringVar(value="AI model: not configured (offline by default)")
    ttk.Label(right, textvariable=ai_config_label, wraplength=270).pack(anchor="w", pady=(2, 4))
    ai_toolbar = ttk.Frame(right, style="Panel.TFrame")
    ai_toolbar.pack(fill="x", pady=(3, 0))
    ai_toolbar_top = ttk.Frame(ai_toolbar, style="Panel.TFrame")
    ai_toolbar_top.pack(fill="x")
    ai_toolbar_bottom = ttk.Frame(ai_toolbar, style="Panel.TFrame")
    ai_toolbar_bottom.pack(fill="x")
    ttk.Button(ai_toolbar_top, text="Configure AI…", command=lambda: configure_ai()).pack(fill="x", pady=2)
    ai_inspect_button = ttk.Button(ai_toolbar_top, text="AI review selected scope…",
                                   command=lambda: inspect_with_ai())
    ai_inspect_button.pack(fill="x", pady=2)
    ai_read_button = ttk.Button(
        ai_toolbar_top, text="Read selected region (vision)…",
        command=lambda: inspect_with_ai("scope_reading"), state="disabled",
    )
    ai_read_button.pack(fill="x", pady=2)
    ttk.Checkbutton(
        ai_toolbar_top, text="Compare confirmed numeric readings locally",
        variable=numeric_reading_opt_in,
    ).pack(anchor="w", pady=2)
    ttk.Checkbutton(
        ai_toolbar_top, text="Compare scene categories locally",
        variable=scene_category_history_opt_in,
    ).pack(anchor="w", pady=2)
    ai_accept_button = ttk.Button(ai_toolbar_bottom, text="Accept training label…",
                                  command=lambda: review_ai(True), state="disabled")
    ai_accept_button.pack(side="left", expand=True, fill="x", padx=(0, 2), pady=2)
    ai_reject_button = ttk.Button(ai_toolbar_bottom, text="Reject suggestion…",
                                  command=lambda: review_ai(False), state="disabled")
    ai_reject_button.pack(side="left", expand=True, fill="x", padx=(2, 0), pady=2)

    ai_content = feature_page_content["ai_assist"]
    ai_scope_summary = tk.StringVar(value="No selected scope. Return to Game Monitor and explicitly allow one window first.")
    ttk.Label(ai_content, textvariable=ai_config_label, style="Section.TLabel").pack(anchor="w")
    ttk.Label(ai_content, textvariable=ai_scope_summary, wraplength=1180,
              justify="left").pack(anchor="w", pady=(8, 10))
    ai_page_toolbar = ttk.Frame(ai_content, style="Panel.TFrame")
    ai_page_toolbar.pack(fill="x", pady=(0, 8))
    ai_page_config_button = ttk.Button(
        ai_page_toolbar, text="Configure AI…", command=lambda: configure_ai(),
    )
    ai_page_config_button.pack(side="left", padx=(0, 5))
    ai_page_inspect_button = ttk.Button(
        ai_page_toolbar, text="AI review selected scope…", command=lambda: inspect_with_ai(),
        state="disabled",
    )
    ai_page_inspect_button.pack(side="left", padx=5)
    ai_page_read_button = ttk.Button(
        ai_page_toolbar, text="Read selected region (vision)…",
        command=lambda: inspect_with_ai("scope_reading"), state="disabled",
    )
    ai_page_read_button.pack(side="left", padx=5)
    ttk.Checkbutton(
        ai_content, text="Compare confirmed numeric readings locally",
        variable=numeric_reading_opt_in,
    ).pack(anchor="w", pady=(0, 4), before=ai_page_toolbar)
    ttk.Checkbutton(
        ai_content, text="Compare scene categories locally",
        variable=scene_category_history_opt_in,
    ).pack(anchor="w", pady=(0, 4), before=ai_page_toolbar)
    ttk.Label(
        ai_content,
        text="Use a paused frame. Complete both confirmed reads on the Game Monitor page without switching pages. Changing pages clears this comparison.",
        wraplength=1180, justify="left", style="Muted.TLabel",
    ).pack(anchor="w", pady=(0, 8), before=ai_page_toolbar)
    ai_page_vision_check = ttk.Checkbutton(
        ai_page_toolbar,
        text="Reviewed selected image and blacked-out exclusions; allow one vision request",
        variable=vision_scope_reviewed,
    )
    ai_page_vision_check.pack(side="left", padx=5)
    ai_page_accept_button = ttk.Button(
        ai_page_toolbar, text="Accept training label…", command=lambda: review_ai(True),
        state="disabled",
    )
    ai_page_accept_button.pack(side="left", padx=5)
    ai_page_reject_button = ttk.Button(
        ai_page_toolbar, text="Reject suggestion…", command=lambda: review_ai(False),
        state="disabled",
    )
    ai_page_reject_button.pack(side="left", padx=5)
    ttk.Button(ai_page_toolbar, text="Privacy & data use…",
               command=lambda: open_about()).pack(side="left", padx=(10, 4))
    ttk.Label(ai_content, text="AI RESPONSE / REVIEW STATE", style="Section.TLabel").pack(anchor="w", pady=(4, 5))
    ai_detail_frame = ttk.Frame(ai_content, style="Panel.TFrame")
    ai_detail_frame.pack(fill="both", expand=True)
    ai_detail_scroll = ttk.Scrollbar(ai_detail_frame, orient="vertical")
    ai_detail_text = tk.Text(
        ai_detail_frame, height=18, wrap="word", state="disabled",
        bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
        relief="flat", padx=10, pady=8, yscrollcommand=ai_detail_scroll.set,
    )
    ai_detail_text.pack(side="left", fill="both", expand=True)
    ai_detail_scroll.configure(command=ai_detail_text.yview)
    ai_detail_scroll.pack(side="right", fill="y")
    ttk.Label(right, text="AI REVIEW", style="Section.TLabel").pack(anchor="w", pady=(3, 0))
    ai_result_frame = ttk.Frame(right, style="Panel.TFrame")
    ai_result_frame.pack(fill="x", expand=False, pady=(4, 6))
    ai_result_scroll = ttk.Scrollbar(ai_result_frame, orient="vertical")
    ai_result_text = tk.Text(
        ai_result_frame, width=34, height=9, wrap="word", state="disabled",
        bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
        relief="flat", padx=8, pady=7, yscrollcommand=ai_result_scroll.set,
    )
    ai_result_text.pack(side="left", fill="both", expand=True)
    ai_result_scroll.configure(command=ai_result_text.yview)
    ai_result_scroll.pack(side="right", fill="y")
    make_location_panel(right, "monitor_ai", selector=True).pack(fill="x", pady=3)
    make_location_panel(ai_content, "ai", selector=True).pack(fill="x", pady=3)
    ttk.Label(ai_content, textvariable=status, wraplength=1180,
              justify="left").pack(anchor="w", pady=(8, 0))

    def sync_ai_detail(*_args):
        text = ai_text.get() or "No AI result. Configure a provider and explicitly confirm each request."
        if numeric_history_text.get():
            text += "\n\n" + numeric_history_text.get()
        if scene_category_history_text.get():
            text += "\n\n" + scene_category_history_text.get()
        replace_text_contents(ai_detail_text, text)
        replace_text_contents(ai_result_text, text)

    ai_text.trace_add("write", sync_ai_detail)
    numeric_history_text.trace_add("write", sync_ai_detail)
    scene_category_history_text.trace_add("write", sync_ai_detail)
    sync_ai_detail()

    footer = ttk.Frame(monitor_content, style="Panel.TFrame", padding=(12, 8))
    footer.pack(fill="x", padx=10, pady=(0, 10))
    ttk.Label(footer, text="EXPORT", style="Section.TLabel").pack(side="left", padx=(0, 12))
    export_training = tk.BooleanVar(value=True)
    export_model = tk.BooleanVar(value=True)
    export_log = tk.BooleanVar(value=False)
    export_review_provenance = tk.BooleanVar(value=False)
    export_review_epoch = [0]
    ttk.Checkbutton(footer, text="Learning data", variable=export_training).pack(side="left", padx=5)
    ttk.Checkbutton(footer, text="Model (included in learning ZIP)", variable=export_model).pack(side="left", padx=5)
    ttk.Checkbutton(footer, text="AI operation / review log", variable=export_log).pack(side="left", padx=5)
    export_button = ttk.Button(footer, text="Export selected…", style="Accent.TButton",
                               command=lambda: export_selected(), state="disabled")
    export_button.pack(side="right", padx=(8, 0))
    ttk.Label(footer, text="Current model format stores its training examples and KNN model together.",
              wraplength=380, justify="left").pack(side="right", padx=8)

    items = []
    target = frame = photo = start = None
    region_selection_token = None
    region_selection_cancel = None
    region_delivery_images = {}
    source_label = source_rect = source_size = None
    frame_timestamp = None
    visual_scope_display_geometry = None
    primary_display_dpi_window = [None]
    narrow_gesture_snapshot = None

    def _current_visual_source_is_current(check_target, check_source):
        if check_target is not None:
            return authorized_source_is_current(api, check_target, check_source)
        return authorized_visual_source_is_current(
            api, None, check_source, visual_scope_display_geometry, source_size,
            primary_display_dpi_window[0],
        )

    def _request_visual_source_is_current(
            check_target, check_source, expected_geometry, expected_size, dpi_window):
        if (check_target is not target or check_source != source_label
                or expected_geometry is not visual_scope_display_geometry
                or expected_size != source_size
                or dpi_window != primary_display_dpi_window[0]):
            return False
        if check_target is not None:
            return True
        return primary_display_scope_is_current(
            api, dpi_window, expected_geometry, expected_size,
        )
    fixed_crop_snapshot = None
    crop_mode = False
    mask_mode = False
    vision_masks = []
    reading_baseline = None
    reading_baseline_scope = None
    reading_baseline_frame_id = None
    reading_baseline_captured_at_ms = None
    reading_baseline_revision = 0
    local_change_reference = None
    local_change_result = None
    local_change_generation = 0
    local_change_request_serial = 0
    local_change_busy = False
    local_change_job_ticket = None
    local_change_poll_after = None
    local_change_results = Queue(maxsize=1)
    local_change_worker_slot = BoundedSemaphore(1)
    bar_measurement_state = BarMeasurementReviewState()
    bar_measurement_generation = 0
    bar_measurement_mode = False
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    bar_form_update = [False]
    bar_roles_revision = [0]
    bar_direction_var.trace_add(
        "write", lambda *_args: bar_measurement_form_changed("direction"),
    )
    for variable in (bar_x_var, bar_y_var, bar_width_var, bar_height_var):
        variable.trace_add(
            "write", lambda *_args: bar_measurement_form_changed("rectangle"),
        )
    bar_roles_confirmed.trace_add(
        "write", lambda *_args: bar_roles_changed(),
    )
    model = PlayStyle()
    practice_window = None
    practice_run = None
    practice_context = None
    practice_generation = 0
    practice_round_serial = 0
    practice_poll_after = None
    practice_poll_ticket = None
    practice_focus_active = False
    model_source = None
    model_source_category = "unknown"
    temporal_policy = None
    temporal_runtime_policy = None
    review_examples = ()
    teach_round_revision = 0
    teach_round_serial = 0
    teach_round_active = False
    teach_round_active_id = None
    teach_round_base_revision = None
    pending_teach_outcome = None
    pending_teach_plan = None
    pending_teach_stale = False
    teach_round_undo_token = None
    teach_round_undo_revision = None
    teach_round_undo_metadata = None
    teach_round_dialog = None
    teach_round_commit_button = None
    teach_round_busy = False
    teach_round_temporal_selected = False
    teach_round_comparison_baseline = None
    teach_round_comparison_generation = 0
    teach_round_comparison_job = None
    teach_round_comparison_button = None
    teach_round_comparison_window = None
    teach_round_comparison_tree = None
    teach_round_policy_sync = [False]
    ai_controller_sync_quality = [None]
    ai_controller_sync_active = [False]
    ai_controller_sync_failed = [False]
    teach_supplement_start_button = None
    teach_supplement_review_button = None
    teach_supplement_undo_button = None
    teach_round_temporal_choice = tk.BooleanVar(master=root, value=False)
    teach_supplement_summary = tk.StringVar(master=root, value="")
    teach_round_status = tk.StringVar(
        master=root, value="No supplementary Teach round is pending. The current model is unchanged."
    )
    teach_round_preview = tk.StringVar(master=root, value="")
    comparison_window = None
    comparison_results = Queue(maxsize=1)
    comparison_generation = 0
    comparison_busy = False
    comparison_holdout_snapshot = None
    historical_comparison_dataset = None
    historical_comparison_examples = None
    historical_comparison_examples_digest = None
    historical_comparison_model = None
    historical_comparison_model_digest = None
    historical_comparison_holdout = None
    historical_review_plan = None
    historical_review_suggestion = None
    historical_comparison_result = None
    historical_review_busy = False
    historical_review_generation = 0
    historical_review_busy_kind = None
    historical_review_epoch = ReviewEpoch()
    historical_request_permit = None
    historical_suggestion_adopted = False
    historical_review_mailbox = None
    historical_review_after = None
    historical_review_results = Queue(maxsize=1)
    numeric_selection_epoch = [0]
    numeric_selection_review_choice = tk.BooleanVar(master=root, value=False)
    numeric_selection_review_choice.trace_add(
        "write", lambda *_args: numeric_selection_epoch.__setitem__(0, numeric_selection_epoch[0] + 1)
    )
    comparison_poll_after = None
    source_imitation_session = SourceImitationSession()
    source_policy_results = None
    source_policy_worker_active = False
    source_policy_worker_token = None
    source_policy_poll_after = None
    source_policy_worker_lock = Lock()
    source_policy_worker_running = [False]
    source_policy_transition_in_progress = [False]
    imitation_strategy = tk.StringVar(master=root, value="PlayStyle")
    practice_strategy_value = [imitation_strategy.get()]
    workspace_panel = None
    teach_controller = None
    imitate_controller = None
    learning_page_host = feature_page_content["learning_data"]
    learning_tabs = ttk.Notebook(learning_page_host)
    learning_tabs.pack(fill="both", expand=True)
    learning_content = ttk.Frame(learning_tabs, style="Shell.TFrame", padding=6)
    visual_data_content = ttk.Frame(learning_tabs, style="Shell.TFrame", padding=12)
    learning_tabs.add(learning_content, text="Learning data workspace")
    learning_tabs.add(visual_data_content, text="Visual teaching projects")
    learning_summary = tk.StringVar(value="No Signal Catch demonstration is loaded or trained yet.")
    ttk.Label(learning_content, text="CURRENT LOCAL DEMONSTRATION", style="Section.TLabel").pack(anchor="w")
    ttk.Button(learning_content, text="Privacy & local file use…",
               command=lambda: open_about()).pack(anchor="w", pady=(2, 6))
    ttk.Label(learning_content, textvariable=learning_summary, wraplength=1160,
              justify="left").pack(anchor="w", pady=(5, 10))
    learning_quality_summary = tk.StringVar(value=format_quality_summary(None))
    ttk.Label(learning_content, textvariable=learning_quality_summary, wraplength=1160,
              justify="left").pack(anchor="w", pady=(0, 10))
    ttk.Label(
        learning_content,
        text="Teach samples and the nearest-neighbor model share one local ZIP. Loading replaces the in-memory model only after confirmation. Exports create a new file and preserve existing files.",
        wraplength=1160, justify="left",
    ).pack(anchor="w", pady=(0, 12))
    learning_export_choices = ttk.Frame(learning_content, style="Panel.TFrame")
    learning_export_choices.pack(anchor="w", pady=(0, 10))
    ttk.Checkbutton(learning_export_choices, text="Learning data", variable=export_training).pack(side="left", padx=(0, 10))
    ttk.Checkbutton(learning_export_choices, text="Model (included in learning ZIP)", variable=export_model).pack(side="left", padx=10)
    ttk.Checkbutton(learning_export_choices, text="AI operation / review log", variable=export_log).pack(side="left", padx=10)
    review_provenance_choice = ttk.Checkbutton(
        learning_content, text="Include round status and AI mode in the learning ZIP",
        variable=export_review_provenance, state="disabled",
    )
    review_provenance_choice.pack(anchor="w", pady=(0, 6))
    learning_actions = ttk.Frame(learning_content, style="Panel.TFrame")
    learning_actions.pack(anchor="w", pady=(0, 10))
    ttk.Button(learning_actions, text="Load local learning ZIP…",
               command=lambda: load_model()).pack(side="left", padx=(0, 6))
    learning_export_button = ttk.Button(
        learning_actions, text="Export selected…", style="Accent.TButton",
        command=lambda: export_selected(), state="disabled",
    )
    learning_export_button.pack(side="left", padx=6)
    review_panel = ttk.Labelframe(
        learning_content, text="Review local examples", padding=8,
    )
    review_panel.pack(fill="x", pady=(0, 8))
    ttk.Label(
        review_panel,
        text=("Rows show numeric observations, action labels and known/unknown source. "
              "Select examples to remove; replacement models are built before any change. "
              "Retracting an AI label removes its training row while keeping the review history."),
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 5))
    review_count = tk.StringVar(master=root, value="No reviewable examples.")
    ttk.Label(review_panel, textvariable=review_count).pack(anchor="w", pady=(0, 4))
    review_table = ttk.Frame(review_panel)
    review_table.pack(fill="x", expand=True)
    review_table.columnconfigure(0, weight=1)
    review_table.rowconfigure(0, weight=1)
    review_tree = ttk.Treeview(
        review_table,
        columns=("sample", "source", "ai_mode", "strategy", "time", "dx", "dy", "action"),
        show="headings", height=6, selectmode="extended",
    )
    for name, title, width in (
            ("sample", "Sample ID", 110), ("source", "Source", 175),
            ("ai_mode", "AI mode", 95), ("strategy", "Included in", 220),
            ("time", "Elapsed seconds", 145), ("dx", "dx", 90),
            ("dy", "dy", 100), ("action", "Action", 100)):
        review_tree.heading(name, text=title)
        review_tree.column(name, width=width, anchor="w", stretch=name in ("source", "strategy"))
    review_scroll = ttk.Scrollbar(review_table, orient="vertical", command=review_tree.yview)
    review_horizontal_scroll = ttk.Scrollbar(
        review_table, orient="horizontal", command=review_tree.xview,
    )
    review_tree.configure(
        yscrollcommand=review_scroll.set,
        xscrollcommand=review_horizontal_scroll.set,
    )
    review_tree.grid(row=0, column=0, sticky="nsew")
    review_scroll.grid(row=0, column=1, sticky="ns")
    review_horizontal_scroll.grid(row=1, column=0, sticky="ew")
    remove_examples_button = ttk.Button(
        review_panel, text="Remove selected and retrain…", state="disabled",
        command=lambda: remove_reviewed_examples(),
    )
    remove_examples_button.pack(anchor="w", pady=(5, 0))
    export_numeric_button = ttk.Button(
        review_panel, text="Export selected examples…", state="disabled",
        command=lambda: export_numeric_selection(),
    )
    export_numeric_button.pack(anchor="w", pady=(5, 0))
    ttk.Checkbutton(
        review_panel, text="Include original round status and AI mode in selected ZIP",
        variable=numeric_selection_review_choice,
    ).pack(anchor="w", pady=(3, 0))
    ttk.Label(
        review_panel,
        text=("Export builds a separate PlayStyle copy from the selected training rows. "
              "It excludes Temporal, visual projects, logs, unselected rows and comparison holdout rows. "
              "The active model and strategy stay unchanged. The optional status describes the original round, which may be partly selected."),
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(3, 0))
    ttk.Label(
        review_panel,
        text=("Compare selected completed human examples as a retrospective holdout. "
              "This is not a pre-hidden independent test set. Each run rebuilds separate models "
              "and does not change the active strategy. AI labels are never holdout answers. "
              "Only completed manual rows are eligible for comparison training or holdout. "
              "Save a comparison set before exporting a learning ZIP to keep its declared partitions."),
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(10, 4))
    comparison_selection_hint = tk.StringVar(
        master=root,
        value=("Select manual rows marked Completed to use as human holdout. "
               "Interrupted and Not recorded rows remain available for imitation."),
    )
    ttk.Label(
        review_panel, textvariable=comparison_selection_hint,
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 4))
    comparison_status_hint = tk.StringVar(master=root, value="")
    ttk.Label(
        review_panel, textvariable=comparison_status_hint,
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 4))
    comparison_actions = ttk.Frame(review_panel, style="Panel.TFrame")
    comparison_actions.pack(fill="x", pady=(2, 0))
    compare_examples_button = ttk.Button(
        comparison_actions, text="Compare selected human holdout…", state="disabled",
        command=lambda: compare_selected_examples(),
    )
    compare_examples_button.pack(side="left", padx=(0, 6))
    export_comparison_button = ttk.Button(
        comparison_actions, text="Preview and export comparison set…", state="disabled",
        command=lambda: export_comparison_set(),
    )
    export_comparison_button.pack(side="left", padx=6)
    load_comparison_button = ttk.Button(
        comparison_actions, text="Load and compare saved set…",
        command=lambda: load_comparison_set(),
    )
    load_comparison_button.pack(side="left", padx=6)
    ttk.Label(
        review_panel,
        text=("Before this review, open AI assist and choose Configure AI… to verify a text-only Ollama local model. "
              "No screen permission or new frame is needed. Return here and compare completed manual rows with at "
              "least one human holdout. Select one completed, unused manual direction from training. Its dx/dy must "
              "be unique across training, holdout and accepted AI rows. The full and answer-excluded groups each "
              "need at least 12 rows and two directions, so keep at least 13 manual training rows. The request sends "
              "fixed instructions and only dx and dy. It excludes the original action and does not change the active "
              "model. An adopted suggestion affects a separate comparison copy only."),
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(10, 4))
    historical_review_status = tk.StringVar(
        master=root,
        value=("First verify a text-only Ollama local model from AI assist with Configure AI… "
               "Then compare completed manual rows with a human holdout here."),
    )
    historical_suggestion_text = tk.StringVar(master=root, value="No local historical suggestion is ready.")
    ttk.Label(
        review_panel, textvariable=historical_review_status,
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 3))
    ttk.Label(
        review_panel, textvariable=historical_suggestion_text,
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 3))
    historical_review_actions = ttk.Frame(review_panel, style="Panel.TFrame")
    historical_review_actions.pack(fill="x", pady=(2, 0))
    historical_review_actions.columnconfigure(0, weight=1)
    historical_review_actions.columnconfigure(1, weight=1)
    historical_request_button = ttk.Button(
        historical_review_actions, text="Review selected row with local AI…",
        state="disabled", command=lambda: request_historical_review(),
    )
    historical_request_button.grid(row=0, column=0, sticky="ew", padx=(0, 4), pady=2)
    historical_adopt_button = ttk.Button(
        historical_review_actions, text="Adopt suggestion for comparison…",
        state="disabled", command=lambda: adopt_historical_suggestion(),
    )
    historical_adopt_button.grid(row=0, column=1, sticky="ew", padx=(4, 0), pady=2)
    historical_reject_button = ttk.Button(
        historical_review_actions, text="Reject suggestion",
        state="disabled", command=lambda: reject_historical_suggestion(),
    )
    historical_reject_button.grid(row=1, column=0, sticky="ew", padx=(0, 4), pady=2)
    historical_export_button = ttk.Button(
        historical_review_actions, text="Preview and export isolated comparison…",
        state="disabled", command=lambda: export_historical_comparison(),
    )
    historical_export_button.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=2)
    review_tree.bind(
        "<<TreeviewSelect>>",
        lambda _event: (
            clear_source_policy(
                "The selected holdout rows changed. Run a new current comparison before using a source policy.",
                clear_binding=True,
            ),
            numeric_selection_epoch.__setitem__(0, numeric_selection_epoch[0] + 1),
            clear_historical_candidate("The selected row changed. Review it again before using a suggestion."),
            numeric_selection_review_choice.set(False) if numeric_selection_review_choice.get() else None,
            export_review_epoch.__setitem__(0, export_review_epoch[0] + 1)
            if export_review_provenance.get() else None,
            update_review_selection_controls(),
        ),
    )
    workspace_panel = LearningWorkspacePanel(
        learning_content, tk, ttk, messagebox, filedialog, simpledialog,
        lambda selected_path: load_model(selected_path),
        get_model=lambda: model,
        get_model_source=lambda: model_source,
        get_temporal_model=lambda: temporal_policy,
        get_active_strategy=lambda: imitation_strategy.get(),
        before_file_dialog=lambda: prepare_learning_file_dialog(),
    )
    visual_data_content.columnconfigure(0, weight=1)
    visual_data_content.rowconfigure(2, weight=1)
    ttk.Label(visual_data_content, text="LOCAL VISUAL TEACHING",
              style="Title.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(
        visual_data_content,
        text=("Each project contains one user-selected visible region. Only reduced numeric features, "
              "confirmed labels, relative times and selected action labels are retained; source images, "
              "window names, file paths and permissions are not stored in the bundle."),
        wraplength=1120, justify="left",
    ).grid(row=1, column=0, sticky="ew", pady=(4, 10))
    visual_projects_row = ttk.Frame(visual_data_content, style="Panel.TFrame")
    visual_projects_row.grid(row=2, column=0, sticky="nsew")
    visual_projects_row.columnconfigure(0, weight=1)
    ttk.Label(visual_projects_row, text="In-memory region project").grid(
        row=0, column=0, sticky="w", padx=6, pady=(5, 2),
    )
    visual_project_combo = ttk.Combobox(
        visual_projects_row, textvariable=visual_project_var,
        values=tuple(visual_projects), state="readonly", width=30,
    )
    visual_project_combo.grid(row=0, column=1, sticky="w", padx=4, pady=(5, 2))
    ttk.Button(visual_projects_row, text="New region project",
               command=lambda: create_visual_project()).grid(
        row=0, column=2, sticky="w", padx=4, pady=(5, 2),
    )
    ttk.Button(visual_projects_row, text="Load visual rows…",
               command=lambda: load_visual_project()).grid(
        row=0, column=3, sticky="w", padx=4, pady=(5, 2),
    )
    ttk.Label(visual_projects_row, textvariable=visual_project_status,
              wraplength=1050, justify="left").grid(
        row=1, column=0, columnspan=4, sticky="ew", padx=6, pady=(2, 7),
    )
    ttk.Button(visual_projects_row, text="Review last segment…",
               command=lambda: start_visual_evaluation()).grid(
        row=0, column=4, sticky="w", padx=4, pady=(5, 2)
    )
    visual_evaluation_panel = ttk.Frame(visual_projects_row, style="Raised.TFrame", padding=6)
    visual_evaluation_panel.grid(row=2, column=0, columnspan=5, sticky="nsew", padx=6, pady=6)
    visual_evaluation_panel.columnconfigure(0, weight=1)
    ttk.Label(visual_evaluation_panel, text="Held-out segment review · temporary model",
              style="Section.TLabel").grid(row=0, column=0, sticky="w")
    visual_evaluation_summary = tk.Text(
        visual_evaluation_panel, height=8, wrap="word", state="disabled", takefocus=True,
    )
    visual_evaluation_summary_scroll = ttk.Scrollbar(
        visual_evaluation_panel, orient="vertical", command=visual_evaluation_summary.yview,
    )
    visual_evaluation_summary.configure(yscrollcommand=visual_evaluation_summary_scroll.set)
    visual_evaluation_summary.grid(row=1, column=0, sticky="nsew", pady=4)
    visual_evaluation_summary_scroll.grid(row=1, column=1, sticky="ns", pady=4)
    visual_evaluation_tree = ttk.Treeview(
        visual_evaluation_panel,
        columns=("id", "expected", "prediction", "status", "action", "predicted_action", "duplicate"),
        show="headings", height=7, selectmode="browse",
    )
    for name, title, width in (
        ("id", "Example", 75), ("expected", "Confirmed label", 180),
        ("prediction", "Predicted label", 180), ("status", "Result", 110),
        ("action", "Action label", 120), ("predicted_action", "Combined result", 130),
        ("duplicate", "Training descriptor", 150),
    ):
        visual_evaluation_tree.heading(name, text=title)
        visual_evaluation_tree.column(name, width=width, anchor="w", stretch=False)
    visual_evaluation_y = ttk.Scrollbar(
        visual_evaluation_panel, orient="vertical", command=visual_evaluation_tree.yview,
    )
    visual_evaluation_x = ttk.Scrollbar(
        visual_evaluation_panel, orient="horizontal", command=visual_evaluation_tree.xview,
    )
    visual_evaluation_tree.configure(
        yscrollcommand=visual_evaluation_y.set, xscrollcommand=visual_evaluation_x.set,
    )
    visual_evaluation_tree.grid(row=2, column=0, sticky="nsew")
    visual_evaluation_y.grid(row=2, column=1, sticky="ns")
    visual_evaluation_x.grid(row=3, column=0, sticky="ew")
    ttk.Button(visual_evaluation_panel, text="Cancel or clear review",
               command=lambda: clear_visual_evaluation()).grid(row=4, column=0, sticky="w", pady=4)
    visual_evaluation_panel.grid_remove()

    visual_review_frame = ttk.Frame(visual_projects_row, style="Raised.TFrame", padding=6)
    visual_review_frame.grid(row=2, column=0, columnspan=4, sticky="nsew", padx=6, pady=4)
    visual_review_frame.rowconfigure(0, weight=1)
    visual_review_frame.columnconfigure(0, weight=1)
    visual_review_frame.rowconfigure(1, weight=0)
    visual_review_tree = ttk.Treeview(
        visual_review_frame,
        columns=("label", "source", "elapsed", "action", "region", "segment"),
        show="headings", height=12, selectmode="extended",
    )
    for name, title, width in (
        ("label", "Confirmed visible state / item", 260),
        ("source", "Teaching input", 150),
        ("elapsed", "Relative time (ms)", 140),
        ("action", "Action label", 130),
        ("region", "Normalized region", 260),
        ("segment", "Segment", 80),
    ):
        visual_review_tree.heading(name, text=title)
        visual_review_tree.column(name, width=width, anchor="w", stretch=name in ("label", "region"))
    visual_review_scroll = ttk.Scrollbar(
        visual_review_frame, orient="vertical", command=visual_review_tree.yview,
    )
    visual_review_horizontal_scroll = ttk.Scrollbar(
        visual_review_frame, orient="horizontal", command=visual_review_tree.xview,
    )
    visual_review_tree.configure(
        yscrollcommand=visual_review_scroll.set,
        xscrollcommand=visual_review_horizontal_scroll.set,
    )
    visual_review_tree.grid(row=0, column=0, sticky="nsew")
    visual_review_scroll.grid(row=0, column=1, sticky="ns")
    visual_review_horizontal_scroll.grid(row=1, column=0, sticky="ew")
    visual_review_actions = ttk.Frame(visual_projects_row, style="Panel.TFrame")
    visual_review_actions.grid(row=3, column=0, columnspan=4, sticky="ew", padx=6, pady=6)
    visual_remove_button = ttk.Button(
        visual_review_actions, text="Remove selected visual examples…",
        command=lambda: remove_visual_examples(), state="disabled",
    )
    visual_remove_button.pack(side="left", padx=(0, 6))
    visual_export_button = ttk.Button(
        visual_review_actions, text="Preview and export v6 visual bundle…",
        command=lambda: export_visual_project(), state="disabled",
    )
    visual_export_button.pack(side="left", padx=6)
    ttk.Button(visual_review_actions, text="Privacy & local data use…",
               command=lambda: open_about()).pack(side="right")
    visual_review_tree.bind(
        "<<TreeviewSelect>>",
        lambda _event: visual_remove_button.configure(
            state="normal" if visual_review_tree.selection() else "disabled"
        ),
    )
    visual_export_selection = ttk.Frame(visual_projects_row, style="Raised.TFrame", padding=6)
    visual_export_selection.grid(
        row=4, column=0, columnspan=4, sticky="nsew", padx=6, pady=(2, 8),
    )
    visual_export_selection.columnconfigure(0, weight=1)
    visual_export_selection.rowconfigure(1, weight=1)
    ttk.Label(
        visual_export_selection,
        text=("Optional projects for the next general learning ZIP. Select one or more reviewed projects. "
              "Nothing is selected by default, and project names are not stored in the bundle."),
        wraplength=1040, justify="left",
    ).grid(row=0, column=0, columnspan=3, sticky="ew", padx=4, pady=(2, 6))
    visual_export_tree = ttk.Treeview(
        visual_export_selection,
        columns=("examples", "labels", "actions", "sources"),
        show="tree headings", height=6, selectmode="extended",
    )
    visual_export_tree.heading("#0", text="Reviewed visual project")
    visual_export_tree.column("#0", width=250, anchor="w", stretch=True)
    for name, title, width in (
        ("examples", "Examples", 90),
        ("labels", "Labels", 90),
        ("actions", "Action labels", 280),
        ("sources", "Input sources", 220),
    ):
        visual_export_tree.heading(name, text=title)
        visual_export_tree.column(name, width=width, anchor="w", stretch=name in ("actions", "sources"))
    visual_export_scroll = ttk.Scrollbar(
        visual_export_selection, orient="vertical", command=visual_export_tree.yview,
    )
    visual_export_horizontal_scroll = ttk.Scrollbar(
        visual_export_selection, orient="horizontal", command=visual_export_tree.xview,
    )
    visual_export_tree.configure(
        yscrollcommand=visual_export_scroll.set,
        xscrollcommand=visual_export_horizontal_scroll.set,
    )
    visual_export_tree.grid(row=1, column=0, sticky="nsew")
    visual_export_scroll.grid(row=1, column=1, sticky="ns")
    visual_export_horizontal_scroll.grid(row=2, column=0, sticky="ew")
    ttk.Label(
        visual_export_selection, textvariable=visual_export_selection_status,
        wraplength=780, justify="left",
    ).grid(row=3, column=0, sticky="ew", padx=4, pady=(5, 2))
    ttk.Button(
        visual_export_selection, text="Clear selection",
        command=lambda: visual_export_tree.selection_set(()),
    ).grid(row=3, column=2, sticky="e", padx=4, pady=(5, 2))
    visual_export_tree.bind(
        "<<TreeviewSelect>>",
        lambda _event: (export_review_epoch.__setitem__(0, export_review_epoch[0] + 1),
                        update_visual_export_selection_status()),
    )
    imitate_layout = ttk.Frame(feature_page_content["imitate"], style="Shell.TFrame")
    imitate_layout.pack(fill="both", expand=True)
    imitate_layout.columnconfigure(0, weight=0, minsize=552)
    imitate_layout.columnconfigure(1, weight=1, minsize=220)
    imitate_layout.rowconfigure(0, weight=1)
    imitate_game_scroll_host = ttk.Frame(
        imitate_layout, style="Shell.TFrame", width=544,
    )
    imitate_game_scroll_host.grid(
        row=0, column=0, sticky="nsew", padx=(0, 8),
    )
    imitate_game_scroll_host.grid_propagate(False)
    imitate_game_scroll_host.columnconfigure(0, weight=1)
    imitate_game_scroll_host.rowconfigure(0, weight=1)
    imitate_game_canvas = tk.Canvas(
        imitate_game_scroll_host, width=520, height=460,
        highlightthickness=0, bd=0, takefocus=True,
    )
    imitate_game_canvas.grid(row=0, column=0, sticky="nsew")
    imitate_game_vertical_scroll = ttk.Scrollbar(
        imitate_game_scroll_host, orient="vertical",
        command=imitate_game_canvas.yview,
    )
    imitate_game_vertical_scroll.grid(row=0, column=1, sticky="ns")
    imitate_game_horizontal_scroll = ttk.Scrollbar(
        imitate_game_scroll_host, orient="horizontal",
        command=imitate_game_canvas.xview,
    )
    imitate_game_horizontal_scroll.grid(row=1, column=0, sticky="ew")
    imitate_game_canvas.configure(
        xscrollcommand=imitate_game_horizontal_scroll.set,
        yscrollcommand=imitate_game_vertical_scroll.set,
    )
    imitate_game_host = ttk.Frame(imitate_game_canvas, style="Shell.TFrame")
    imitate_game_window = imitate_game_canvas.create_window(
        (0, 0), window=imitate_game_host, anchor="nw",
    )

    def update_imitate_game_scroll_region(_event=None):
        bounds = imitate_game_canvas.bbox("all")
        if bounds is not None:
            width = max(imitate_game_canvas.winfo_width(), bounds[2])
            height = max(imitate_game_canvas.winfo_height(), bounds[3])
            imitate_game_canvas.configure(scrollregion=(0, 0, width, height))

    def resize_imitate_game_viewport(event):
        width = max(1, event.width)
        wraplength = max(160, width - 48)
        pending = list(imitate_game_host.winfo_children())
        while pending:
            widget = pending.pop()
            try:
                if widget.winfo_class() in {"Label", "TLabel"}:
                    widget.configure(wraplength=wraplength)
                pending.extend(widget.winfo_children())
            except tk.TclError:
                continue
        try:
            imitate_game_host.update_idletasks()
            content_width = max(width, imitate_game_host.winfo_reqwidth())
            imitate_game_canvas.itemconfigure(
                imitate_game_window, width=content_width,
            )
        except tk.TclError:
            return
        update_imitate_game_scroll_region()

    def reveal_imitate_game_focus(event):
        try:
            canvas_left = imitate_game_canvas.winfo_rootx()
            canvas_top = imitate_game_canvas.winfo_rooty()
            canvas_right = canvas_left + imitate_game_canvas.winfo_width()
            canvas_bottom = canvas_top + imitate_game_canvas.winfo_height()
            focused_left = event.widget.winfo_rootx()
            focused_top = event.widget.winfo_rooty()
            focused_right = focused_left + max(1, event.widget.winfo_width())
            focused_bottom = focused_top + max(1, event.widget.winfo_height())
            bounds = imitate_game_canvas.bbox("all")
            if bounds is None:
                return
            total_width = max(1, bounds[2] - bounds[0])
            total_height = max(1, bounds[3] - bounds[1])
            current_x = imitate_game_canvas.xview()[0]
            current_y = imitate_game_canvas.yview()[0]
            if focused_left < canvas_left:
                current_x -= (canvas_left - focused_left) / total_width
            elif focused_right > canvas_right:
                current_x += (focused_right - canvas_right) / total_width
            if focused_top < canvas_top:
                current_y -= (canvas_top - focused_top) / total_height
            elif focused_bottom > canvas_bottom:
                current_y += (focused_bottom - canvas_bottom) / total_height
            imitate_game_canvas.xview_moveto(min(1.0, max(0.0, current_x)))
            imitate_game_canvas.yview_moveto(min(1.0, max(0.0, current_y)))
        except tk.TclError:
            return

    def bind_imitate_game_focus_widgets(widget):
        try:
            children = widget.winfo_children()
        except tk.TclError:
            return
        for child in children:
            try:
                child.bind("<FocusIn>", reveal_imitate_game_focus, add="+")
            except tk.TclError:
                pass
            bind_imitate_game_focus_widgets(child)

    imitate_game_canvas.bind("<Configure>", resize_imitate_game_viewport)
    imitate_game_host.bind("<Configure>", update_imitate_game_scroll_region)
    source_policy_scroll_host = ttk.Frame(
        imitate_layout, style="Shell.TFrame", width=220,
    )
    source_policy_scroll_host.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
    source_policy_scroll_host.grid_propagate(False)
    source_policy_scroll_host.columnconfigure(0, weight=1)
    source_policy_scroll_host.rowconfigure(0, weight=1)
    source_policy_scroll_canvas = tk.Canvas(
        source_policy_scroll_host, width=1, height=1,
        highlightthickness=0, bd=0, takefocus=True,
    )
    source_policy_scroll_canvas.grid(row=0, column=0, sticky="nsew")
    source_policy_scrollbar = ttk.Scrollbar(
        source_policy_scroll_host, orient="vertical",
        command=source_policy_scroll_canvas.yview,
    )
    source_policy_scrollbar.grid(row=0, column=1, sticky="ns")
    source_policy_scroll_canvas.configure(yscrollcommand=source_policy_scrollbar.set)
    source_policy_scroll_content = ttk.Frame(source_policy_scroll_canvas, style="Panel.TFrame")
    source_policy_scroll_content.columnconfigure(0, weight=1)
    source_policy_scroll_window = source_policy_scroll_canvas.create_window(
        (0, 0), window=source_policy_scroll_content, anchor="nw",
    )

    def update_source_policy_scroll_region(_event=None):
        bounds = source_policy_scroll_canvas.bbox("all")
        if bounds is not None:
            source_policy_scroll_canvas.configure(scrollregion=bounds)

    def resize_source_policy_viewport(event):
        width = max(1, event.width)
        source_policy_scroll_canvas.itemconfigure(source_policy_scroll_window, width=width)
        wraplength = max(160, width - 24)
        for label in (
                imitation_strategy_status_label,
                source_policy_description_label,
                source_policy_status_label):
            label.configure(wraplength=wraplength)

    def reveal_source_policy_focus(event):
        try:
            canvas_top = source_policy_scroll_canvas.winfo_rooty()
            canvas_bottom = canvas_top + source_policy_scroll_canvas.winfo_height()
            focused_top = event.widget.winfo_rooty()
            focused_bottom = focused_top + max(1, event.widget.winfo_height())
            bounds = source_policy_scroll_canvas.bbox("all")
            total_height = max(1, bounds[3] - bounds[1]) if bounds is not None else 1
            current_top = source_policy_scroll_canvas.yview()[0]
            if focused_top < canvas_top:
                current_top -= (canvas_top - focused_top) / total_height
            elif focused_bottom > canvas_bottom:
                current_top += (focused_bottom - canvas_bottom) / total_height
            else:
                return
            source_policy_scroll_canvas.yview_moveto(min(1.0, max(0.0, current_top)))
        except Exception:
            pass

    source_policy_scroll_canvas.bind("<Configure>", resize_source_policy_viewport)
    source_policy_scroll_content.bind("<Configure>", update_source_policy_scroll_region)

    imitate_strategy_panel = ttk.Frame(source_policy_scroll_content, style="Panel.TFrame")
    imitate_strategy_panel.pack(fill="x", pady=(0, 8))
    ttk.Label(imitate_strategy_panel, text="Selected local strategy", style="Section.TLabel").pack(anchor="w")
    strategy_buttons = ttk.Frame(imitate_strategy_panel, style="Panel.TFrame")
    strategy_buttons.pack(fill="x", pady=(3, 2))
    strategy_buttons.columnconfigure(0, weight=1)
    playstyle_strategy_button = ttk.Radiobutton(
        strategy_buttons, text="PlayStyle (position model)", variable=imitation_strategy,
        value="PlayStyle", command=lambda: select_imitation_strategy("PlayStyle"),
    )
    playstyle_strategy_button.grid(row=0, column=0, sticky="w", pady=1)
    temporal_strategy_button = ttk.Radiobutton(
        strategy_buttons, text="Temporal imitation (sequence model)", variable=imitation_strategy,
        value="Temporal", command=lambda: select_imitation_strategy("Temporal"),
        state="disabled",
    )
    temporal_strategy_button.grid(row=1, column=0, sticky="w", pady=1)
    imitation_strategy_status = tk.StringVar(
        master=root,
        value="PlayStyle is selected. Temporal imitation is opt-in and needs a compatible discrete Teach set or v5 ZIP.",
    )
    imitation_strategy_status_label = ttk.Label(
        imitate_strategy_panel, textvariable=imitation_strategy_status,
        wraplength=320, justify="left",
    )
    imitation_strategy_status_label.pack(anchor="w", pady=(2, 0))
    source_policy_panel = ttk.Labelframe(
        source_policy_scroll_content, text="Recorded input family", padding=8,
    )
    source_policy_panel.pack(fill="x", pady=(0, 8))
    source_policy_description_label = ttk.Label(
        source_policy_panel,
        text=("Preview uses only completed manual Signal Catch rows from one recorded input family. "
              "Keyboard actions are integers. Pointer and controller actions are recorded float values, "
              "including an observed 0.0. These values do not identify a physical device. "
              "Preview is local and sends no input."),
        wraplength=320, justify="left",
    )
    source_policy_description_label.pack(anchor="w", pady=(0, 5))
    source_policy_choice = tk.StringVar(master=root, value=SOURCE_LABELS["manual_keyboard"])
    source_policy_family_row = ttk.Frame(source_policy_panel, style="Panel.TFrame")
    source_policy_family_row.pack(fill="x", pady=(0, 3))
    ttk.Label(source_policy_family_row, text="Input family").pack(anchor="w", pady=(0, 2))
    source_policy_category = ttk.Combobox(
        source_policy_family_row, textvariable=source_policy_choice,
        values=tuple(SOURCE_LABELS.values()), state="readonly", width=27,
    )
    source_policy_category.pack(fill="x", padx=(0, 4))
    source_policy_actions = ttk.Frame(source_policy_panel, style="Panel.TFrame")
    source_policy_actions.pack(fill="x", pady=(0, 4))
    source_policy_preview_button = ttk.Button(
        source_policy_actions, text="Preview source policy",
        command=lambda: start_source_policy_preview(), state="disabled",
    )
    source_policy_preview_button.pack(fill="x", pady=2)
    source_policy_use_button = ttk.Button(
        source_policy_actions, text="Use source policy\nfor Imitate",
        command=lambda: activate_source_policy(), state="disabled",
    )
    source_policy_use_button.pack(fill="x", pady=2)
    source_policy_stop_button = ttk.Button(
        source_policy_actions, text="Stop using source\npolicy",
        command=lambda: clear_source_policy(
            "The source policy was stopped. The previously selected strategy is restored.",
            clear_binding=False,
        ), state="disabled",
    )
    source_policy_stop_button.pack(fill="x", pady=2)
    source_policy_cancel_button = ttk.Button(
        source_policy_actions, text="Cancel preview",
        command=lambda: cancel_source_policy_preview(), state="disabled",
    )
    source_policy_cancel_button.pack(fill="x", pady=2)
    source_policy_status = tk.StringVar(
        master=root,
        value=source_policy_status_text(),
    )
    source_policy_status_label = ttk.Label(
        source_policy_panel, textvariable=source_policy_status,
        wraplength=320, justify="left",
    )
    source_policy_status_label.pack(anchor="w", pady=(2, 4))
    source_policy_report_frame = ttk.Frame(source_policy_panel, style="Panel.TFrame")
    source_policy_report_frame.pack(fill="both", expand=True)
    source_policy_report_frame.columnconfigure(0, weight=1)
    source_policy_report_frame.rowconfigure(0, weight=1)
    source_policy_report = tk.Text(
        source_policy_report_frame, wrap="word", width=40, height=8,
        state="disabled", takefocus=True,
    )
    source_policy_report_scroll = ttk.Scrollbar(
        source_policy_report_frame, orient="vertical", command=source_policy_report.yview,
    )
    source_policy_report.configure(yscrollcommand=source_policy_report_scroll.set)
    source_policy_report.grid(row=0, column=0, sticky="nsew")
    source_policy_report_scroll.grid(row=0, column=1, sticky="ns")
    for source_policy_focus_widget in (
            playstyle_strategy_button, temporal_strategy_button, source_policy_category,
            source_policy_preview_button, source_policy_use_button,
            source_policy_stop_button, source_policy_cancel_button,
            source_policy_report, source_policy_report_scroll, source_policy_scrollbar):
        source_policy_focus_widget.bind("<FocusIn>", reveal_source_policy_focus, add="+")
    ttk.Label(learning_content, textvariable=status, wraplength=1160,
              justify="left").pack(anchor="w", pady=(8, 0))
    session = AnalysisSession()
    ai_send_gate = OneShotSendGate()
    ai_review_epoch = ReviewEpoch()
    numeric_reading_session = NumericReadingSession()
    numeric_reading_revision = [0]
    numeric_reading_ticket = [None]
    numeric_reading_expiry = [None]
    scene_history_session = [None]
    scene_history_revision = [0]
    scene_history_ticket = [None]
    scene_history_expiry = [None]
    scene_history_expiry_serial = [0]

    def clear_numeric_reading():
        numeric_reading_revision[0] += 1
        if numeric_reading_expiry[0] is not None:
            try:
                root.after_cancel(numeric_reading_expiry[0][0])
            except Exception:
                pass
            numeric_reading_expiry[0] = None
        numeric_reading_ticket[0] = None
        numeric_reading_session.clear()
        numeric_history_text.set("")

    def schedule_numeric_reading_expiry(token):
        previous = numeric_reading_expiry[0]
        if previous is not None:
            root.after_cancel(previous[0])
        numeric_reading_expiry[0] = None

        def expire():
            if numeric_reading_expiry[0] is not None and numeric_reading_expiry[0][1] == token:
                numeric_reading_expiry[0] = None
                clear_numeric_reading()

        timer = root.after(30_000, expire)
        numeric_reading_expiry[0] = (timer, token)

    def clear_scene_history():
        """Clear the opt-in category comparison and every callback tied to it. OpenAI-Codex"""
        scene_history_revision[0] += 1
        scene_history_expiry_serial[0] += 1
        if scene_history_expiry[0] is not None:
            try:
                root.after_cancel(scene_history_expiry[0][0])
            except Exception:
                pass
            scene_history_expiry[0] = None
        scene_history_ticket[0] = None
        session_value = scene_history_session[0]
        scene_history_session[0] = None
        if session_value is not None:
            try:
                session_value.clear()
            except Exception:
                pass
        try:
            scene_category_history_text.set("")
        except Exception:
            pass

    def scene_history_module():
        """Load the optional bounded comparison core only when a user opts in. OpenAI-Codex"""
        from shadowplayer_worker.perception import scene_history
        return scene_history

    def schedule_scene_history_expiry():
        """Expire one local scene comparison after its bounded review window. OpenAI-Codex"""
        previous = scene_history_expiry[0]
        if previous is not None:
            try:
                root.after_cancel(previous[0])
            except Exception:
                pass
        scene_history_expiry[0] = None
        scene_history_expiry_serial[0] += 1
        token = object()
        serial = scene_history_expiry_serial[0]

        def expire():
            if (scene_history_expiry[0] is not None
                    and scene_history_expiry[0][1] is token
                    and scene_history_expiry_serial[0] == serial):
                scene_history_expiry[0] = None
                scene_history_revision[0] += 1
                scene_history_ticket[0] = None
                session_value = scene_history_session[0]
                scene_history_session[0] = None
                if session_value is not None:
                    try:
                        session_value.clear()
                    except Exception:
                        pass
                scene_category_history_text.set("")

        try:
            timer = root.after(30_000, expire)
        except Exception:
            clear_scene_history()
            return False
        scene_history_expiry[0] = (timer, token)
        return True

    def discard_scene_history_request(token):
        ticket = scene_history_ticket[0]
        if ticket is not None and ticket[0] == token:
            clear_scene_history()

    def discard_numeric_reading_request(token):
        if numeric_reading_ticket[0] is not None and numeric_reading_ticket[0][0] == token:
            clear_numeric_reading()
        discard_scene_history_request(token)

    def numeric_opt_in_changed(*_args):
        clear_numeric_reading()
        ai_review_epoch.invalidate()

    numeric_review_trace = numeric_reading_opt_in.trace_add("write", numeric_opt_in_changed)

    def scene_category_history_opt_in_changed(*_args):
        clear_scene_history()

    scene_category_history_trace = scene_category_history_opt_in.trace_add(
        "write", scene_category_history_opt_in_changed,
    )
    vision_review_consuming = [False]

    def vision_review_changed(*_args):
        if not vision_review_consuming[0]:
            ai_review_epoch.invalidate()

    def consume_vision_review():
        vision_review_consuming[0] = True
        try:
            vision_scope_reviewed.set(False)
        finally:
            vision_review_consuming[0] = False

    vision_review_trace = vision_scope_reviewed.trace_add("write", vision_review_changed)
    ai_config = None
    ai_local_model_proof = None
    ai_model_selections = {}
    ai_model_history = {}
    ai_provider_selection = ["ollama_local"]
    ai_config_dialog = [None]
    ai_inspection = ai_observation = None
    ai_visual_verification = None
    ai_signal_binding = None
    ai_reviewed = False
    ai_result_request_token = None
    ai_review_busy = False
    ai_review_token = None
    ai_reviews = ReviewLedger()
    ai_active_mailbox = None
    ai_request_serial = 0
    ai_transport_slots = BoundedSemaphore(3)
    ollama_local_discovery_slots = BoundedSemaphore(1)
    preview_results = Queue(maxsize=1)
    preview_lock = Lock()
    preview_stop_event = None
    preview_generation = 0
    preview_running = False

    def cancel_preview_poll(handle):
        try:
            root.after_cancel(handle)
        except tk.TclError:
            pass

    preview_poll_loop = SingleCallbackLoop(root.after, cancel_preview_poll, delay_ms=50)
    source_controls_open = True
    ai_worker_busy = False
    ai_worker_token = None
    ai_worker_after = None
    ai_worker_scope = None
    log_lines = []
    status_redaction_in_progress = False

    def current_configured_secrets():
        if ai_config is not None and ai_config.api_key:
            return (ai_config.api_key,)
        return ()

    def toggle_sources():
        nonlocal source_controls_open
        source_controls_open = not source_controls_open
        if source_controls_open:
            source_body.pack(fill="x")
            source_toggle.configure(text="Input sources  ▾")
        else:
            source_body.pack_forget()
            source_toggle.configure(text="Input sources  ▸")

    def append_log_event(message):
        message = _safe_configured_text(message, current_configured_secrets())
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        append_bounded_log(log_lines, f"{timestamp}  {message}")
        log_text_widget.configure(state="normal")
        log_text_widget.delete("1.0", "end")
        log_text_widget.insert("end", "\n\n".join(log_lines))
        log_text_widget.configure(state="disabled")
        if auto_follow.get():
            log_text_widget.see("end")

    def record_status(*_args):
        nonlocal status_redaction_in_progress
        if status_redaction_in_progress:
            return
        message = status.get().strip()
        safe_message = _safe_configured_text(message, current_configured_secrets())
        if safe_message != message:
            status_redaction_in_progress = True
            try:
                status.set(safe_message)
            finally:
                status_redaction_in_progress = False
            message = safe_message
        if not message or log_lines and log_lines[-1].endswith("  " + message):
            return
        append_log_event(message)

    status.trace_add("write", record_status)
    record_status()

    def current_teach_round_state():
        return RoundState(
            teach_round_revision, model, temporal_policy, tuple(review_examples),
        )

    def make_teach_round_comparison_baseline():
        """Freeze the pre-round state and its live identity for read-only comparison."""
        return {
            "state": deepcopy(current_teach_round_state()),
            "revision": teach_round_revision,
            "live_model": model,
            "model_rows": learning_model_row_snapshot(model),
            "live_temporal": temporal_policy,
            "temporal_snapshot": (
                deepcopy(temporal_policy.to_dict())
                if temporal_policy is not None else None
            ),
            "live_examples": review_examples,
            "examples_snapshot": tuple(review_examples),
            "model_source": model_source,
            "model_source_category": model_source_category,
            "strategy": imitation_strategy.get(),
        }

    def invalidate_teach_round_comparison(_reason="The comparison is no longer current."):
        """Cancel the current read-only job and close its view without changing the pending round."""
        nonlocal teach_round_comparison_generation, teach_round_comparison_job
        nonlocal teach_round_comparison_window, teach_round_comparison_tree
        teach_round_comparison_generation += 1
        job = teach_round_comparison_job
        if job is not None:
            job["invalidated"] = True
            job["cancel"].set()
            if job["done"].is_set():
                teach_round_comparison_job = None
        if teach_round_comparison_window is not None:
            try:
                if teach_round_comparison_window.winfo_exists():
                    teach_round_comparison_window.destroy()
            except Exception:
                pass
        teach_round_comparison_window = None
        teach_round_comparison_tree = None
        update_teach_supplement_controls()
        return True

    def teach_round_comparison_job_is_current(job):
        """Check the result token, pending round, view owner and pre-round state together."""
        if not (
            job is teach_round_comparison_job
            and not job["invalidated"]
            and not job["cancel"].is_set()
            and job["generation"] == teach_round_comparison_generation
            and job["window"] is teach_round_comparison_window
            and teach_round_comparison_baseline_is_current(
                job["baseline"], job["outcome"], job["parent"],
            )
        ):
            return False
        try:
            return bool(job["window"].winfo_exists())
        except Exception:
            return False

    def teach_round_comparison_baseline_is_current(
            baseline, outcome, parent=None, *, allow_practice_handoff=False):
        """Reject late results unless the exact pre-round learning state is still current."""
        page_is_current = (
            active_page == "teach"
            or (allow_practice_handoff is True and active_page == "monitor")
        )
        if (baseline is None or baseline is not teach_round_comparison_baseline
                or outcome is not pending_teach_outcome or pending_teach_stale
                or teach_round_active or not page_is_current
                or teach_round_revision != baseline["revision"]
                or teach_round_base_revision != baseline["revision"]
                or getattr(outcome, "base_revision", None) != baseline["revision"]
                or model is not baseline["live_model"]
                or temporal_policy is not baseline["live_temporal"]
                or review_examples is not baseline["live_examples"]
                or tuple(review_examples) != baseline["examples_snapshot"]
                or model_source != baseline["model_source"]
                or model_source_category != baseline["model_source_category"]):
            return False
        if parent is not None and teach_round_dialog is not parent:
            return False
        try:
            if imitation_strategy.get() != baseline["strategy"]:
                return False
            if learning_model_row_snapshot(model) != baseline["model_rows"]:
                return False
            temporal_snapshot = (
                deepcopy(temporal_policy.to_dict())
                if temporal_policy is not None else None
            )
            if temporal_snapshot != baseline["temporal_snapshot"]:
                return False
            if parent is not None and not parent.winfo_exists():
                return False
        except Exception:
            return False
        return True

    def teach_comparison_action(result, row=None, *, outcome=False):
        if outcome:
            value = row.demonstrated_action
            if type(value) is int:
                return {-1: "-1 (left)", 0: "0 (pause/release)", 1: "1 (right)"}[value]
            direction = "left" if value < 0 else "right" if value > 0 else "pause/release"
            return f"{value:.6g} ({direction})"
        return format_teach_comparison_prediction(result)[0]

    def teach_comparison_match(result):
        if result.model_status == "unavailable":
            return "unavailable"
        if result.direction_match is None:
            return "not scored"
        return "match" if result.direction_match else "mismatch"

    def locate_teach_timing_deviation(window, strategy_index):
        job = teach_round_comparison_job
        if (job is None or job.get("window") is not window or job.get("phase") != "ready"
                or not teach_round_comparison_job_is_current(job)):
            return False
        if strategy_index not in (0, 1, 2):
            return False
        item = job["comparison"].timing[strategy_index]
        event = next((e for e in item.events if e.status in ("missed", "extra")), None)
        if event is None:
            event = next((e for e in item.events if e.status == "unknown"), None)
        if event is None:
            tree = job["tree"]
            tree.selection_remove(*tree.selection())
            if item.model_status == "unavailable":
                message = "This strategy is unavailable. No timing comparison can be made."
            elif not item.comparable_pairs:
                message = "No comparable observation pairs are available for this strategy."
            else:
                message = "No timing difference was found in the comparable observation pairs."
            job["status"].configure(text=message)
            return False
        row = event.prediction_row if event.status == "extra" else event.demonstration_row
        tree = job["tree"]
        iid = f"teach-comparison-{row}"
        tree.selection_set(iid)
        tree.focus(iid)
        tree.see(iid)
        tree.focus_set()
        detail = format_teach_timing_event(event)
        if item.model_status == "unavailable":
            detail = f"This strategy is unavailable. {detail}"
        elif not item.comparable_pairs:
            detail = f"No comparable observation pairs are available. {detail}"
        job["status"].configure(text=detail)
        return True

    def close_teach_round_comparison(expected_window=None):
        if (expected_window is not None
                and expected_window is not teach_round_comparison_window):
            return "break"
        if pending_teach_outcome is not None and not pending_teach_stale:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The comparison was closed or cancelled. The pending round remains reviewable and no learning data changed."
            ))
        invalidate_teach_round_comparison("Teach comparison was closed or cancelled.")
        return "break"

    def render_teach_round_comparison_rows(job, start=0):
        if not teach_round_comparison_job_is_current(job):
            if teach_round_comparison_job is job:
                invalidate_teach_round_comparison("The comparison became stale before display.")
            return
        comparison = job.get("comparison")
        tree = job.get("tree")
        if comparison is None or tree is None:
            invalidate_teach_round_comparison("The comparison view is no longer available.")
            return
        try:
            pose_counts = job["pose_counts"]
            batch_end = min(start + 48, len(comparison.rows))
            for row in comparison.rows[start:batch_end]:
                play = row.play_style
                temporal = row.temporal
                fixed = row.fixed_dx_rule
                if row.is_zero_action:
                    action_text = "0 (pause/release)"
                elif type(row.demonstrated_action) is int:
                    action_text = format_teach_comparison_direction(row.demonstrated_action)
                else:
                    action_text = teach_comparison_action(None, row, outcome=True)
                magnitudes = tuple(
                    f"{result.absolute_magnitude_error:.6g}"
                    if result.absolute_magnitude_error is not None else "—"
                    for result in (play, temporal, fixed)
                )
                tree.insert("", "end", iid=f"teach-comparison-{row.row_number}", values=(
                    row.row_number, f"{row.timestamp:.3f}s", row.source_category,
                    f"{row.dx:g}, {row.dy:g}",
                    "Seen before" if row.seen_in_prior_state else "Unseen before",
                    pose_counts[(row.dx, row.dy)],
                    action_text,
                    format_teach_comparison_direction(row.demonstrated_direction),
                    format_teach_comparison_direction(row.last_nonzero_demonstrated_direction),
                    "yes" if row.is_zero_action else "no",
                    "yes" if row.demonstrated_turn else "no",
                    teach_comparison_action(play), format_teach_comparison_reason(play.reason_code),
                    teach_comparison_match(play), magnitudes[0],
                    teach_comparison_action(temporal), format_teach_comparison_reason(temporal.reason_code),
                    temporal.temporal_context or "—", teach_comparison_match(temporal), magnitudes[1],
                    teach_comparison_action(fixed), format_teach_comparison_reason(fixed.reason_code),
                    teach_comparison_match(fixed), magnitudes[2],
                    *job["timing_cells"].get(row.row_number, ("", "", "")),
                ))
            if batch_end < len(comparison.rows):
                root.after(1, render_teach_round_comparison_rows, job, batch_end)
            elif teach_round_comparison_job_is_current(job):
                job["phase"] = "ready"
                job["status"].configure(text=(
                    f"Comparison complete: {len(comparison.rows)} pending rows. "
                    "The frozen model and pending round remain unchanged."
                ))
                update_teach_supplement_controls()
        except Exception:
            if teach_round_comparison_job is job:
                invalidate_teach_round_comparison(
                    "The comparison could not be displayed completely."
                )
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The comparison could not be displayed completely. The pending round and active model remain unchanged."
                ))

    def finish_teach_round_comparison(job, result):
        if teach_round_comparison_job is not job:
            return
        if not teach_round_comparison_job_is_current(job):
            invalidate_teach_round_comparison("A stale comparison result was discarded.")
            return
        result_state, comparison = result
        if result_state != "complete":
            invalidate_teach_round_comparison("The read-only comparison did not complete.")
            message = (
                "The comparison was cancelled. The pending round remains unchanged."
                if result_state == "cancelled"
                else "The comparison could not be calculated. The pending round and active model remain unchanged."
            )
            run_teach_round_ui_update(lambda: teach_round_status.set(message))
            return
        try:
            job["comparison"] = comparison
            job["phase"] = "rendering"
            pose_counts = {}
            for row in comparison.rows:
                key = (row.dx, row.dy)
                pose_counts[key] = pose_counts.get(key, 0) + 1
            job["pose_counts"] = pose_counts
            timing_cells = {}
            for index, summary in enumerate(comparison.timing):
                for event in summary.events:
                    row_number = (event.prediction_row if event.status == "extra"
                                  else event.demonstration_row)
                    cells = timing_cells.setdefault(row_number, ["", "", ""])
                    label = format_teach_timing_event(event)
                    cells[index] = f"{cells[index]} | {label}" if cells[index] else label
            job["timing_cells"] = timing_cells
            job["headline"].configure(text=format_teach_comparison_headline(comparison))
            job["summary"].configure(state="normal")
            job["summary"].delete("1.0", "end")
            job["summary"].insert("1.0", format_teach_comparison_summary(comparison))
            job["summary"].configure(state="disabled")
            render_teach_round_comparison_rows(job)
        except Exception:
            if teach_round_comparison_job is job:
                invalidate_teach_round_comparison(
                    "The comparison could not be displayed completely."
                )
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The comparison could not be displayed completely. The pending round and active model remain unchanged."
                ))

    def poll_teach_round_comparison(job):
        nonlocal teach_round_comparison_job
        if teach_round_comparison_job is not job:
            return
        if (not job.get("invalidated")
                and not teach_round_comparison_job_is_current(job)):
            invalidate_teach_round_comparison("The frozen comparison state changed while calculating.")
            if teach_round_comparison_job is not job:
                return
        if not job["done"].is_set():
            try:
                root.after(40, poll_teach_round_comparison, job)
            except Exception:
                invalidate_teach_round_comparison("The comparison could not be polled safely.")
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The comparison view could not be updated. The pending round remains reviewable and unchanged."
                ))
            return
        if job.get("invalidated"):
            teach_round_comparison_job = None
            update_teach_supplement_controls()
            return
        try:
            result = job["results"].get_nowait()
        except Empty:
            result = ("error", None)
        finish_teach_round_comparison(job, result)

    def compare_pending_teach_round(expected_outcome, expected_parent):
        nonlocal teach_round_comparison_generation, teach_round_comparison_job
        nonlocal teach_round_comparison_window, teach_round_comparison_tree
        outcome = pending_teach_outcome
        parent = teach_round_dialog
        if outcome is not expected_outcome or parent is not expected_parent:
            return False
        job = teach_round_comparison_job
        if job is not None:
            if not job.get("invalidated"):
                try:
                    if (teach_round_comparison_job_is_current(job)
                            and job["window"].winfo_exists()):
                        job["window"].lift()
                        return True
                except Exception:
                    pass
                invalidate_teach_round_comparison("The comparison window is no longer available.")
                job = teach_round_comparison_job
            if job is not None and not job["done"].is_set():
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The cancelled comparison is stopping. The pending round remains unchanged."
                ))
                return False
            if teach_round_comparison_job is job:
                teach_round_comparison_job = None
        baseline = teach_round_comparison_baseline
        if (outcome is None or getattr(outcome, "completed", False) is not True
                or teach_round_active or teach_round_busy or pending_teach_stale
                or parent is None or active_page != "teach"
                or not teach_round_comparison_baseline_is_current(baseline, outcome, parent)):
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "This round cannot be compared because its frozen pre-round state is no longer current. "
                "The pending round remains reviewable; discard it if its state changed."
            ))
            update_teach_supplement_controls()
            return False
        teach_round_comparison_generation += 1
        generation = teach_round_comparison_generation
        window = None
        worker = None
        try:
            window = tk.Toplevel(parent)
            window.title("Compare pending Teach round")
            window.geometry("1180x760")
            window.minsize(760, 500)
            window.transient(parent)
            shell = ttk.Frame(window, padding=10)
            shell.pack(fill="both", expand=True)
            shell.columnconfigure(0, weight=1)
            shell.rowconfigure(3, weight=1)
            shell.rowconfigure(4, weight=3)
            ttk.Label(
                shell,
                text=("Read-only comparison with the frozen model from before this round. "
                      "Predictions are compared with your demonstrated actions only after calculation."),
                wraplength=1120, justify="left",
            ).grid(row=0, column=0, sticky="ew", pady=(0, 5))
            status_label = ttk.Label(shell, text="Preparing a local comparison…")
            status_label.grid(row=1, column=0, sticky="ew", pady=(0, 5))
            headline = ttk.Label(
                shell,
                text="Predictions are being calculated from the frozen pre-round state.",
                wraplength=1120, justify="left",
            )
            headline.grid(row=2, column=0, sticky="ew", pady=(0, 5))
            summary_frame = ttk.Frame(shell)
            summary_frame.grid(row=3, column=0, sticky="nsew")
            summary_frame.columnconfigure(0, weight=1)
            summary_frame.rowconfigure(0, weight=1)
            summary = tk.Text(summary_frame, height=8, wrap="word", state="disabled")
            summary_scroll = ttk.Scrollbar(
                summary_frame, orient="vertical", command=summary.yview,
            )
            summary.configure(yscrollcommand=summary_scroll.set)
            summary.grid(row=0, column=0, sticky="nsew")
            summary_scroll.grid(row=0, column=1, sticky="ns")
            detail_frame = ttk.Frame(shell)
            detail_frame.grid(row=4, column=0, sticky="nsew", pady=(6, 0))
            detail_frame.columnconfigure(0, weight=1)
            detail_frame.rowconfigure(0, weight=1)
            columns = (
                "row", "time", "source", "pose", "prior", "round_count",
                "demonstrated", "direction", "last_direction", "pause", "turn",
                "play_prediction", "play_reason", "play_match", "play_magnitude",
                "temporal_prediction", "temporal_reason", "temporal_context",
                "temporal_match", "temporal_magnitude", "rule_prediction",
                "rule_reason", "rule_match", "rule_magnitude",
                "play_timing", "temporal_timing", "rule_timing",
            )
            tree = ttk.Treeview(detail_frame, columns=columns, show="headings", height=12)
            titles = (
                ("row", "Row", 55), ("time", "Round time", 90),
                ("source", "Input source", 145), ("pose", "dx, dy", 105),
                ("prior", "Prior pose", 125), ("round_count", "Same pose in round", 130),
                ("demonstrated", "Demonstrated action", 145), ("direction", "Direction", 80),
                ("last_direction", "Last non-zero", 100), ("pause", "Pause", 65),
                ("turn", "Turn", 65), ("play_prediction", "PlayStyle prediction", 145),
                ("play_reason", "PlayStyle reason", 150), ("play_match", "PlayStyle direction", 125),
                ("play_magnitude", "PlayStyle magnitude error", 155),
                ("temporal_prediction", "Temporal prediction", 145),
                ("temporal_reason", "Temporal reason", 145),
                ("temporal_context", "Temporal context", 115),
                ("temporal_match", "Temporal direction", 125),
                ("temporal_magnitude", "Temporal magnitude error", 155),
                ("rule_prediction", "Fixed dx reference", 140),
                ("rule_reason", "Reference reason", 115),
                ("rule_match", "Reference direction", 125),
                ("rule_magnitude", "Reference magnitude error", 155),
                ("play_timing", "PlayStyle timing", 360),
                ("temporal_timing", "Temporal timing", 360),
                ("rule_timing", "Fixed rule timing", 360),
            )
            for name, title, width in titles:
                tree.heading(name, text=title)
                tree.column(name, width=width, minwidth=45, stretch=False, anchor="w")
            vertical = ttk.Scrollbar(detail_frame, orient="vertical", command=tree.yview)
            horizontal = ttk.Scrollbar(detail_frame, orient="horizontal", command=tree.xview)
            tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
            tree.grid(row=0, column=0, sticky="nsew")
            vertical.grid(row=0, column=1, sticky="ns")
            horizontal.grid(row=1, column=0, sticky="ew")
            actions = ttk.Frame(shell)
            actions.grid(row=5, column=0, sticky="ew", pady=(7, 0))
            ttk.Button(
                actions, text="Cancel comparison",
                command=lambda owner=window: close_teach_round_comparison(owner),
            ).pack(side="left")
            timing_choice = ttk.Combobox(
                actions, state="readonly", width=19,
                values=("PlayStyle", "Temporal", "Fixed dx rule"),
            )
            bind_display_choices(timing_choice)
            timing_choice.current(0)
            timing_choice.pack(side="left", padx=(8, 2))
            ttk.Button(
                actions, text="Find first timing difference",
                command=lambda owner=window: locate_teach_timing_deviation(owner, timing_choice.current()),
            ).pack(side="left")
            ttk.Label(
                actions,
                text="Closing or cancelling keeps the pending round. No data is saved or appended.",
                wraplength=900, justify="left",
            ).pack(side="left", padx=(8, 0))
            window.bind(
                "<Escape>",
                lambda _event, owner=window: close_teach_round_comparison(owner),
            )
            window.protocol(
                "WM_DELETE_WINDOW", lambda owner=window: close_teach_round_comparison(owner),
            )
            job = {
                "generation": generation,
                "cancel": Event(),
                "done": Event(),
                "results": Queue(maxsize=1),
                "baseline": baseline,
                "outcome": outcome,
                "parent": parent,
                "window": window,
                "tree": tree,
                "headline": headline,
                "summary": summary,
                "status": status_label,
                "phase": "starting",
                "invalidated": False,
            }
            teach_round_comparison_window = window
            teach_round_comparison_tree = tree
            teach_round_comparison_job = job

            def calculate_teach_round_comparison():
                try:
                    value = compare_teach_round(
                        baseline["state"], outcome,
                        cancelled=job["cancel"].is_set,
                    )
                    result = ("complete", value)
                except TeachComparisonCancelled:
                    result = ("cancelled", None)
                except Exception:
                    result = ("error", None)
                try:
                    job["results"].put_nowait(result)
                except Exception:
                    pass
                finally:
                    job["done"].set()

            worker = Thread(target=calculate_teach_round_comparison, daemon=True)
            job["thread"] = worker
            try:
                root.after(40, poll_teach_round_comparison, job)
                worker.start()
            except Exception:
                job["invalidated"] = True
                job["cancel"].set()
                started = getattr(worker, "ident", None) is not None
                if not started:
                    job["done"].set()
                try:
                    if not started:
                        job["results"].put_nowait(("error", None))
                except Exception:
                    pass
                invalidate_teach_round_comparison("The local comparison could not be started.")
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The comparison could not be started. The pending round and active model remain unchanged."
                ))
                return False
            update_teach_supplement_controls()
            return True
        except Exception:
            failed_job = teach_round_comparison_job
            if failed_job is not None and failed_job.get("generation") == generation:
                failed_job["invalidated"] = True
                failed_job["cancel"].set()
                worker = failed_job.get("thread")
                if worker is None or getattr(worker, "ident", None) is None:
                    failed_job["done"].set()
                    teach_round_comparison_job = None
            if window is not None:
                try:
                    window.destroy()
                except Exception:
                    pass
            teach_round_comparison_window = None
            teach_round_comparison_tree = None
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The comparison view could not be opened. The pending round and active model remain unchanged."
            ))
            update_teach_supplement_controls()
            return False

    def close_teach_round_dialog(expected_dialog=None):
        nonlocal teach_round_dialog, teach_round_commit_button
        nonlocal teach_round_comparison_button
        if expected_dialog is not None and expected_dialog is not teach_round_dialog:
            return False
        invalidate_teach_round_comparison("The Teach review window was closed.")
        if teach_round_dialog is not None:
            try:
                if teach_round_dialog.winfo_exists():
                    teach_round_dialog.destroy()
            except Exception:
                pass
            teach_round_dialog = None
        teach_round_commit_button = None
        teach_round_comparison_button = None
        return True

    def stop_active_teach_supplement(reason):
        """Stop an active supplement before changing any learning data or policy."""
        nonlocal teach_round_active, teach_round_active_id, teach_round_base_revision
        controller = teach_controller
        try:
            controller_active = getattr(controller, "supplement_active", False)
        except Exception:
            controller_active = True
        if not teach_round_active and controller_active is not True:
            return True
        stop = getattr(controller, "stop", None)
        if not callable(stop):
            run_teach_round_ui_update(
                lambda: teach_round_status.set(
                    "Learning data was kept because the active Teach supplement could not be stopped safely."
                ),
                lambda: status.set("Learning data was kept; Teach supplement stop was unavailable."),
            )
            return False
        try:
            stop(reason)
            if getattr(controller, "supplement_active", False) is True:
                raise RuntimeError("The Teach controller remained active")
        except Exception as error:
            try:
                controller_active = getattr(controller, "supplement_active", True)
            except Exception:
                controller_active = True
            if controller_active is not True:
                teach_round_active = False
                teach_round_active_id = None
                teach_round_base_revision = None
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(
                lambda: teach_round_status.set(
                    "Learning data was kept because the active Teach supplement did not stop cleanly. "
                    + safe_detail
                ),
                lambda: status.set("Learning data was kept; Teach supplement stop did not finish cleanly."),
            )
            return False
        if teach_round_active:
            # A compatible controller may not deliver the optional completion callback.
            teach_round_active = False
            teach_round_active_id = None
            teach_round_base_revision = None
            run_teach_round_ui_update(
                lambda: teach_round_status.set(
                    "The Teach supplement stopped without a review result. No rows were added."
                ),
                lambda: status.set("Teach supplement stopped without a review result; no rows were added."),
            )
        return True

    def refresh_teach_supplement_summary():
        count = model.sample_count
        readiness = "ready" if model.ready else "not trained"
        quality = format_quality_summary(getattr(model, "teach_quality", None))
        temporal_count = sum(item.temporal_order is not None for item in review_examples)
        teach_supplement_summary.set(
            f"Current PlayStyle: {count}/{PlayStyle.CAPACITY} rows, {readiness}; "
            f"remaining capacity {PlayStyle.CAPACITY - count}. Current quality: {quality} "
            f"Temporal rows: {temporal_count}. Selected strategy: {imitation_strategy.get()} (unchanged by supplement)."
        )

    def update_teach_supplement_controls():
        try:
            refresh_teach_supplement_summary()
            if teach_supplement_start_button is None:
                return
            controller_ready = callable(getattr(teach_controller, "start_supplement", None))
            pending = pending_teach_outcome is not None
            sample_count = getattr(model, "sample_count", 0)
            teach_supplement_start_button.configure(
                state=("normal" if controller_ready and not teach_round_active
                       and not pending and not teach_round_busy
                       and sample_count < PlayStyle.CAPACITY else "disabled")
            )
            teach_supplement_review_button.configure(
                state="normal" if pending and not teach_round_active and not teach_round_busy else "disabled"
            )
            can_undo = (
                teach_round_undo_token is not None
                and teach_round_undo_revision == teach_round_revision
                and not teach_round_active and not pending and not teach_round_busy
            )
            teach_supplement_undo_button.configure(state="normal" if can_undo else "disabled")
            comparison_ready = (
                pending_teach_outcome is not None
                and getattr(pending_teach_outcome, "completed", False) is True
                and bool(getattr(pending_teach_outcome, "rows", ()))
                and not pending_teach_stale
                and not teach_round_active
                and not teach_round_busy
                and active_page == "teach"
                and teach_round_comparison_baseline is not None
                and teach_round_comparison_baseline["revision"] == teach_round_revision
                and getattr(pending_teach_outcome, "base_revision", None) == teach_round_revision
            )
            if teach_round_comparison_button is not None:
                teach_round_comparison_button.configure(
                    state=("normal" if comparison_ready else "disabled"),
                )
        except Exception:
            return

    def invalidate_teach_round_state(message):
        """Advance the review revision and make prepared candidates noncommittable."""
        nonlocal teach_round_revision, pending_teach_plan, pending_teach_stale
        nonlocal teach_round_undo_token, teach_round_undo_revision, teach_round_undo_metadata
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        stop_active_practice("invalid")
        teach_round_comparison_baseline = None
        if teach_round_revision < MAX_TEACH_ROUND_REVISION:
            teach_round_revision += 1
        pending_teach_plan = None
        pending_teach_stale = pending_teach_outcome is not None
        teach_round_undo_token = None
        teach_round_undo_revision = None
        teach_round_undo_metadata = None
        teach_round_temporal_selected = False
        run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
        close_teach_round_dialog()
        if pending_teach_outcome is not None:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The learning data changed after this round. Its rows remain reviewable but cannot be appended; "
                "discard them before starting another supplement."
            ))
            run_teach_round_ui_update(lambda: teach_round_preview.set(message))
        else:
            run_teach_round_ui_update(
                lambda: teach_round_status.set(message), lambda: status.set(message),
            )
            run_teach_round_ui_update(lambda: teach_round_preview.set(""))
        update_teach_supplement_controls()

    def prepare_teach_round_candidate():
        nonlocal pending_teach_plan, pending_teach_stale
        outcome = pending_teach_outcome
        if outcome is None:
            run_teach_round_ui_update(
                lambda: teach_round_preview.set("No pending Teach round is available."),
            )
            return None
        if (pending_teach_stale or outcome.base_revision != teach_round_revision
                or teach_round_base_revision != outcome.base_revision):
            pending_teach_stale = True
            pending_teach_plan = None
            run_teach_round_ui_update(lambda: teach_round_preview.set(
                "The active learning data changed after this round began. "
                "The rows can only be reviewed and discarded."
            ))
            return None
        if getattr(outcome, "completed", None) is not True or not outcome.rows:
            pending_teach_plan = None
            run_teach_round_ui_update(lambda: teach_round_preview.set(
                "This result is for inspection and discard only. It has no complete set of usable learning rows."
            ))
            return None
        try:
            state = current_teach_round_state()
            plan = prepare_round_append(
                state, outcome, teach_round_temporal_selected,
            )
            pending_teach_plan = plan
            preview = format_teach_append_preview(state, plan)
            run_teach_round_ui_update(lambda: teach_round_preview.set(preview))
            return plan
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            pending_teach_plan = None
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(lambda: teach_round_preview.set(
                "No candidate was prepared. The active model and rows are unchanged. " + safe_detail
            ))
            return None

    def receive_teach_supplement(outcome, *, practice_handoff=False,
                                 practice_miss=False):
        nonlocal teach_round_active, teach_round_active_id, teach_round_base_revision
        nonlocal pending_teach_outcome, pending_teach_plan, pending_teach_stale
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        if (not teach_round_active or teach_round_active_id is None
                or getattr(outcome, "round_id", None) != teach_round_active_id
                or getattr(outcome, "base_revision", None) != teach_round_base_revision):
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "A stale Teach supplement result was ignored. The current learning data was kept."
            ))
            update_teach_supplement_controls()
            return False
        teach_round_active = False
        teach_round_active_id = None
        pending_teach_outcome = outcome
        pending_teach_plan = None
        pending_teach_stale = outcome.base_revision != teach_round_revision
        teach_round_temporal_selected = False
        invalidate_teach_round_comparison("A new Teach round result replaced the previous comparison.")
        run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
        try:
            outcome_text = format_teach_round_outcome(
                outcome, practice_miss=practice_miss,
            )
        except (ValueError, TypeError, AttributeError):
            pending_teach_stale = True
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The Teach supplement result was invalid and cannot be applied. "
                "The active model and saved rows were kept."
            ))
            run_teach_round_ui_update(lambda: teach_round_preview.set(
                "Discard the invalid pending result before starting another round."
            ))
            update_teach_supplement_controls()
            return False
        if pending_teach_stale:
            teach_round_comparison_baseline = None
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The active learning data changed during this round. Review the rows, then discard them."
            ))
            run_teach_round_ui_update(lambda: teach_round_preview.set(
                outcome_text + "\nThis result was captured against an older revision and cannot be appended."
            ))
        elif outcome.completed:
            if not teach_round_comparison_baseline_is_current(
                    teach_round_comparison_baseline, outcome,
                    allow_practice_handoff=practice_handoff is True):
                pending_teach_stale = True
                teach_round_comparison_baseline = None
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The pre-round model or learning rows changed. This result is review-only and cannot be compared or appended."
                ))
                run_teach_round_ui_update(lambda: teach_round_preview.set(
                    outcome_text + "\nThe original comparison baseline is no longer current."
                ))
                update_teach_supplement_controls()
                return False
            if not outcome.rows:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "No learning rows were retained. Inspect or discard this result."
                ))
                update_teach_supplement_controls()
                return True
            plan = prepare_teach_round_candidate()
            if plan is None or not plan.committable:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The completed supplement is pending review. No model or existing row has changed."
                ))
            else:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The completed supplement is pending explicit review and confirmation."
                ))
        else:
            teach_round_comparison_baseline = None
            if practice_miss is True:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "Practice missed at landing review. Its 18 manual actions are pending inspection only; no rows were added."
                ))
                run_teach_round_ui_update(lambda: teach_round_preview.set(
                    outcome_text + "\nInspect or discard these rows. They cannot be appended or trained."
                ))
            else:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "The supplement was interrupted. Its rows are review-only and will not be added automatically."
                ))
                run_teach_round_ui_update(lambda: teach_round_preview.set(
                    outcome_text + "\nThe existing model and all saved rows remain unchanged."
                ))
        teach_round_base_revision = outcome.base_revision
        update_teach_supplement_controls()
        return True

    def start_teach_supplement():
        nonlocal teach_round_serial, teach_round_active, teach_round_active_id
        nonlocal teach_round_base_revision, teach_round_busy
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        if teach_round_busy or teach_round_active or pending_teach_outcome is not None:
            return False
        start_supplement = getattr(teach_controller, "start_supplement", None)
        if not callable(start_supplement):
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Supplementary Teach is unavailable in this build. The existing one-round Teach remains unchanged."
            ))
            update_teach_supplement_controls()
            return False
        if model.sample_count >= PlayStyle.CAPACITY:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "PlayStyle is at its 2,048-row limit. Export the current data or remove reviewed rows before starting a supplement."
            ))
            update_teach_supplement_controls()
            return False
        teach_round_temporal_selected = False
        run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
        base_revision = teach_round_revision
        if not messagebox.askokcancel(
                "Start a supplementary Teach round",
                "Start a new in-app Signal Catch round using the currently selected input sources? "
                "The current model and rows will remain unchanged until you review and confirm an append. "
                "Interrupted rows can only be reviewed or discarded. AI labels and holdout examples are excluded. "
                "No input is sent to another program.",
                parent=root,
        ):
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Supplementary Teach was not started; the current model and rows were kept."
            ))
            return False
        if base_revision != teach_round_revision or teach_round_active or pending_teach_outcome is not None:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Learning data changed during confirmation. No supplement was started."
            ))
            update_teach_supplement_controls()
            return False
        if teach_round_serial >= MAX_TEACH_ROUND_REVISION:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "The session round identifier limit was reached. Restart the app to begin another round."
            ))
            return False
        try:
            comparison_baseline = make_teach_round_comparison_baseline()
        except Exception as error:
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "A safe pre-round comparison snapshot could not be prepared. No supplement was started. "
                + safe_detail
            ), lambda: status.set("A pre-round comparison snapshot could not be prepared; no supplement was started."))
            return False
        if comparison_baseline["revision"] != base_revision:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Learning data changed while preparing the pre-round snapshot. No supplement was started."
            ))
            return False
        teach_round_serial += 1
        teach_round_comparison_baseline = comparison_baseline
        teach_round_active = True
        teach_round_active_id = teach_round_serial
        teach_round_base_revision = base_revision
        teach_round_busy = True
        update_teach_supplement_controls()
        try:
            started = start_supplement(teach_round_active_id, base_revision)
            if type(started) is not bool or not started:
                raise RuntimeError("The Teach controller did not start the supplement")
            if getattr(teach_controller, "supplement_active", True) is not True:
                raise RuntimeError("The Teach controller did not confirm an active supplement")
        except Exception as error:
            teach_round_active = False
            teach_round_active_id = None
            teach_round_base_revision = None
            teach_round_comparison_baseline = None
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Supplementary Teach did not start. The current model and rows were kept. " + safe_detail
            ), lambda: status.set("Supplementary Teach did not start. The current model and rows were kept."))
            return False
        finally:
            teach_round_busy = False
            update_teach_supplement_controls()
        run_teach_round_ui_update(lambda: teach_round_status.set(
            f"Supplementary Teach round {teach_round_serial} is recording. "
            f"The current {model.sample_count} row(s) and model remain active until review and confirmation."
        ), lambda: status.set("Supplementary Teach is recording; the current model remains active."))
        return True

    def discard_teach_supplement(expected_outcome=None, expected_dialog=None):
        nonlocal pending_teach_outcome, pending_teach_plan, pending_teach_stale
        nonlocal teach_round_base_revision
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        if (expected_outcome is not None
                and (pending_teach_outcome is not expected_outcome
                     or teach_round_dialog is not expected_dialog)):
            return False
        if pending_teach_outcome is None or teach_round_busy:
            return False
        outcome = pending_teach_outcome
        dialog = teach_round_dialog
        revision = teach_round_revision
        confirmed = messagebox.askyesno(
                "Discard pending Teach round",
                "Discard only the pending supplementary rows? The active model, existing examples, "
                "selected strategy, and any saved files will remain unchanged.",
                parent=root,
        )
        if (pending_teach_outcome is not outcome
                or teach_round_dialog is not dialog
                or teach_round_revision != revision
                or teach_round_busy
                or (dialog is not None and active_page != "teach")):
            return False
        if dialog is not None:
            try:
                if not dialog.winfo_exists():
                    return False
            except Exception:
                return False
        if confirmed is not True:
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Pending Teach rows were kept for review; no model data changed."
            ))
            return False
        invalidate_teach_round_comparison("The pending Teach round was discarded.")
        close_teach_round_dialog()
        pending_teach_outcome = None
        pending_teach_plan = None
        pending_teach_stale = False
        teach_round_base_revision = None
        teach_round_temporal_selected = False
        teach_round_comparison_baseline = None
        run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
        run_teach_round_ui_update(lambda: teach_round_preview.set(""))
        run_teach_round_ui_update(lambda: teach_round_status.set(
            "Pending Teach rows were discarded. The active model and existing examples were kept."
        ))
        update_teach_supplement_controls()
        return True

    def show_teach_supplement_review():
        nonlocal teach_round_dialog, teach_round_commit_button
        nonlocal teach_round_comparison_button
        outcome = pending_teach_outcome
        if outcome is None or teach_round_active or teach_round_busy:
            return
        if teach_round_dialog is not None:
            try:
                if teach_round_dialog.winfo_exists():
                    teach_round_dialog.lift()
                    return
            except Exception:
                teach_round_dialog = None
        dialog = tk.Toplevel(root)
        teach_round_dialog = dialog
        dialog.title("Review supplementary Teach round")
        dialog.geometry("940x650")
        dialog.minsize(420, 340)
        dialog.transient(root)
        shell = ttk.Frame(dialog, padding=8)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(0, weight=1)
        viewport = tk.Canvas(shell, highlightthickness=0, takefocus=True)
        viewport.grid(row=0, column=0, sticky="nsew")
        scroll_y = ttk.Scrollbar(shell, orient="vertical", command=viewport.yview)
        scroll_x = ttk.Scrollbar(shell, orient="horizontal", command=viewport.xview)
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        viewport.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        body = ttk.Frame(viewport, padding=8)
        body_window = viewport.create_window(0, 0, window=body, anchor="nw")
        body.bind("<Configure>", lambda event: viewport.configure(scrollregion=viewport.bbox("all")))
        viewport.bind("<Configure>", lambda event: viewport.itemconfigure(
            body_window, width=max(400, event.width),
        ))
        viewport.bind("<Prior>", lambda event: (viewport.yview_scroll(-1, "pages"), "break")[1])
        viewport.bind("<Next>", lambda event: (viewport.yview_scroll(1, "pages"), "break")[1])
        def reveal_review_focus(event):
            widget = event.widget
            ancestor = widget
            while ancestor is not None and ancestor is not body:
                ancestor = getattr(ancestor, "master", None)
            if ancestor is not body:
                return
            top = widget.winfo_rooty() - body.winfo_rooty()
            bottom = top + widget.winfo_height()
            visible_top = viewport.canvasy(0)
            visible_bottom = viewport.canvasy(viewport.winfo_height())
            height = max(1, body.winfo_height())
            if top < visible_top:
                viewport.yview_moveto(max(0, top) / height)
            elif bottom > visible_bottom:
                viewport.yview_moveto(max(0, bottom - viewport.winfo_height()) / height)

        dialog.bind("<FocusIn>", reveal_review_focus, add="+")
        body.columnconfigure(0, weight=1)
        ttk.Label(body, textvariable=teach_round_status, wraplength=400,
                  justify="left").grid(row=0, column=0, sticky="ew", pady=(0, 5))
        ttk.Label(body, textvariable=teach_round_preview, wraplength=400,
                  justify="left").grid(row=1, column=0, sticky="ew", pady=(0, 7))
        filters = ttk.Frame(body)
        filters.grid(row=2, column=0, sticky="ew", pady=(0, 5))
        filters.columnconfigure(0, weight=1)
        filters.columnconfigure(1, weight=1)
        view_choice = ttk.Combobox(filters, state="readonly", values=(
            "All rows", "Direction changes", "Direct reversals", "Zero starts", "Zero rows",
        ), width=17)
        bind_display_choices(view_choice)
        view_choice.current(0)
        view_choice.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        source_choice = ttk.Combobox(filters, state="readonly", values=(
            "All sources", "Keyboard", "Pointer", "Game controller", "Mixed sources",
        ), width=17)
        bind_display_choices(source_choice)
        source_choice.current(0)
        source_choice.grid(row=0, column=1, sticky="ew")
        rows_frame = ttk.Frame(body)
        rows_frame.grid(row=3, column=0, sticky="nsew")
        rows_frame.columnconfigure(0, weight=1)
        rows_frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(
            rows_frame, columns=("index", "time", "action", "dx", "dy", "source", "change"),
            show="headings", height=8, selectmode="browse",
        )
        for column, title, width in (
            ("index", "Original row", 90), ("time", "Round time (s)", 130),
            ("dx", "X (px)", 90), ("dy", "Y (px)", 90),
            ("action", "Recorded action", 160),
            ("source", "Input source", 140), ("change", "Observation", 150),
        ):
            tree.heading(column, text=title)
            tree.column(column, width=width, anchor="w", stretch=column in ("action", "source"))
        vertical = ttk.Scrollbar(rows_frame, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(rows_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        count_label = ttk.Label(body, wraplength=400, justify="left")
        count_label.grid(row=4, column=0, sticky="ew", pady=(4, 2))
        detail_label = ttk.Label(body, wraplength=400, justify="left")
        detail_label.grid(row=5, column=0, sticky="ew", pady=(2, 5))
        navigation = ttk.Frame(body)
        navigation.grid(row=6, column=0, sticky="ew", pady=(2, 5))
        try:
            review = review_teach_rows(
                outcome.rows, outcome.sample_sources, segment_starts=outcome.segment_starts,
            )
        except ValueError:
            review = review_teach_rows((), ())
            count_label.configure(text="These observations cannot be displayed safely.")
        table = TeachReviewTable(
            review, tree, after=dialog.after, cancel=dialog.after_cancel,
            is_current=lambda: (teach_round_dialog is dialog and pending_teach_outcome is outcome
                                and active_page == "teach"
                                and bool(dialog.winfo_exists())),
            on_detail=lambda text: detail_label.configure(text=text),
            on_count=lambda text: count_label.configure(
                text=(text + f" Direction changes {len(review.direction_indices)}. "
                      f"Direct reversals {len(review.reversal_indices)}. "
                      f"Zero starts {len(review.zero_start_indices)}. "
                      f"Same-direction amount changes {review.magnitude_change_count}.")
            ),
        )
        def apply_review_filter(event=None):
            views = ("all", "direction_changes", "reversals", "zero_starts", "zeros")
            sources = (None, "manual_keyboard", "manual_pointer", "manual_game_controller", "mixed")
            table.set_filter(views[view_choice.current()], sources[source_choice.current()])

        view_choice.bind("<<ComboboxSelected>>", apply_review_filter)
        source_choice.bind("<<ComboboxSelected>>", apply_review_filter)
        tree.bind("<<TreeviewSelect>>", lambda event: table.selection_changed())
        dialog.bind("<Destroy>", lambda event: table.close() if event.widget is dialog else None, add="+")
        navigation.columnconfigure(0, weight=1)
        navigation.columnconfigure(1, weight=1)
        for column, (label, step) in enumerate((("Previous shown row", -1), ("Next shown row", 1))):
            ttk.Button(navigation, text=label, command=lambda n=step: table.navigate(n)).grid(
                row=0, column=column, sticky="ew", padx=2, pady=2,
            )
        ttk.Button(navigation, text="Show all rows", command=lambda: (
            view_choice.current(0), source_choice.current(0), apply_review_filter(),
        )).grid(row=1, column=0, columnspan=2, sticky="ew", padx=2, pady=2)
        apply_review_filter()
        quality_text = "Round quality metrics are unavailable."
        if outcome.omitted_count:
            quality_text = (
                f"Observed {len(outcome.rows) + outcome.omitted_count} frames. "
                f"Kept {len(outcome.rows)} learning rows. "
                f"Skipped {outcome.omitted_count} uncertain intervals. "
                "The legacy quality summary cannot represent filtered rows."
            )
        elif outcome.quality:
            try:
                quality_text = format_quality_summary(dict(outcome.quality))
            except (TypeError, ValueError):
                pass
        ttk.Label(body, text=quality_text, wraplength=400,
                  justify="left").grid(row=7, column=0, sticky="ew", pady=(6, 2))
        ttk.Label(
            body, wraplength=400, justify="left",
            text=("Direction changes use adjacent observations in the original order. "
                  "A direct reversal needs two opposite nonzero directions. "
                  "Zero in older data may include an uncertain interval. "
                  "Time between observations does not measure a held key."),
        ).grid(row=8, column=0, sticky="ew", pady=(2, 5))
        review_state = (
            "This round was interrupted and can only be inspected."
            if not outcome.completed else
            "No learning rows are available to submit."
            if not outcome.rows else
            "This round is out of date and can only be inspected."
            if pending_teach_stale else
            "This completed round is pending your review."
        )
        ttk.Label(body, text=review_state, wraplength=400, justify="left").grid(
            row=9, column=0, sticky="ew", pady=(2, 5),
        )
        temporal_choice_displayed = run_teach_round_ui_update(
            lambda: teach_round_temporal_choice.set(teach_round_temporal_selected),
        )
        temporal_checkbox = ttk.Checkbutton(
            body,
            text="Include a new temporal segment for discrete actions",
            variable=teach_round_temporal_choice,
            command=lambda item=outcome, owner=dialog:
                refresh_teach_supplement_candidate(item, owner),
        )
        temporal_checkbox.grid(row=10, column=0, sticky="w", pady=(4, 2))
        controls = ttk.Frame(shell)
        controls.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        controls.columnconfigure(0, weight=1)
        controls.columnconfigure(1, weight=1)
        teach_round_comparison_button = ttk.Button(
            controls, text="Compare with existing model…",
            command=lambda item=outcome, owner=dialog:
                compare_pending_teach_round(item, owner), state="disabled",
        )
        teach_round_comparison_button.grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        teach_round_commit_button = ttk.Button(
            controls,
            text=("Confirm append" if outcome.completed and outcome.rows
                  else "Append unavailable (inspect only)"),
            style="Accent.TButton",
            command=lambda item=outcome, owner=dialog:
                confirm_teach_supplement_append(item, owner), state="disabled",
        )
        teach_round_commit_button.grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        discard_button = ttk.Button(
            controls, text="Discard pending round…",
            command=lambda item=outcome, owner=dialog:
                discard_teach_supplement(item, owner),
        )
        discard_button.grid(row=1, column=0, sticky="ew", padx=2, pady=2)
        close_button = ttk.Button(
            controls, text="Close",
            command=lambda owner=dialog: close_teach_round_dialog(owner),
        )
        close_button.grid(row=1, column=1, sticky="ew", padx=2, pady=2)
        def arrange_review_buttons(event):
            if event.widget is not controls:
                return
            buttons = (teach_round_comparison_button, teach_round_commit_button,
                       discard_button, close_button)
            columns = 1 if event.width < 560 else 2
            for index, button in enumerate(buttons):
                button.grid_configure(row=index // columns, column=index % columns)

        controls.bind("<Configure>", arrange_review_buttons)

        if not outcome.completed or not outcome.rows or pending_teach_stale or not temporal_choice_displayed:
            temporal_checkbox.configure(state="disabled")
        elif outcome.completed and outcome.rows:
            plan = prepare_teach_round_candidate()
            if plan is not None and plan.committable and not pending_teach_stale:
                teach_round_commit_button.configure(state="normal")
            elif (len(outcome.rows) + current_teach_round_state().play_style.sample_count
                  > PlayStyle.CAPACITY):
                ttk.Label(
                    body, text="The model has insufficient capacity for the whole round. The round can still be inspected or discarded.",
                    wraplength=400, justify="left",
                ).grid(row=11, column=0, sticky="ew", pady=(4, 2))
        dialog.protocol(
            "WM_DELETE_WINDOW", lambda owner=dialog: close_teach_round_dialog(owner),
        )
        update_teach_supplement_controls()

    def refresh_teach_supplement_candidate(expected_outcome=None, expected_dialog=None):
        nonlocal teach_round_temporal_selected
        if (expected_outcome is not None
                and (pending_teach_outcome is not expected_outcome
                     or teach_round_dialog is not expected_dialog)):
            return None
        try:
            teach_round_temporal_selected = bool(teach_round_temporal_choice.get())
        except Exception:
            teach_round_temporal_selected = False
        plan = prepare_teach_round_candidate()
        if teach_round_commit_button is not None:
            try:
                exists = (teach_round_dialog is not None
                          and teach_round_dialog.winfo_exists())
            except Exception:
                exists = False
            run_teach_round_ui_update(lambda: teach_round_commit_button.configure(
                state=("normal" if exists and plan is not None
                       and plan.committable and not pending_teach_stale
                       and not teach_round_busy else "disabled")
            ))
        return plan

    def apply_teach_round_state(state, source, source_category):
        nonlocal model, temporal_policy, temporal_runtime_policy, review_examples
        nonlocal model_source, model_source_category
        if not stop_active_teach_supplement(
                "A learning-state update stopped the active Teach supplement before replacement."):
            raise RuntimeError("The active Teach supplement could not be stopped before replacement")
        previous = (
            model, temporal_policy, temporal_runtime_policy, review_examples,
            model_source, model_source_category,
        )
        candidate_runtime = (
            TemporalPolicyAdapter(state.temporal_policy)
            if state.temporal_policy is not None else None
        )

        def set_controller_policies(candidate):
            if teach_controller is not None:
                result = teach_controller.set_policy(candidate)
                if result is False:
                    raise RuntimeError("The Teach controller rejected the learning state")
            apply_selected_imitation_policy()

        try:
            model = state.play_style
            temporal_policy = state.temporal_policy
            temporal_runtime_policy = candidate_runtime
            review_examples = tuple(state.examples)
            model_source = source
            model_source_category = source_category
            run_teach_policy_state_sync(
                teach_round_policy_sync,
                lambda: set_controller_policies(model),
            )
            render_review_examples()
            update_imitation_strategy_controls()
            refresh_learning_summary()
            update_export_button()
            return True
        except Exception:
            (
                model, temporal_policy, temporal_runtime_policy, review_examples,
                model_source, model_source_category,
            ) = previous
            try:
                run_teach_policy_state_sync(
                    teach_round_policy_sync,
                    lambda: set_controller_policies(model),
                )
                render_review_examples()
                update_imitation_strategy_controls()
                refresh_learning_summary()
                update_export_button()
            except Exception:
                pass
            raise

    def confirm_teach_supplement_append(expected_outcome=None, expected_dialog=None):
        nonlocal teach_round_busy, teach_round_revision
        nonlocal pending_teach_outcome, pending_teach_plan, pending_teach_stale
        nonlocal teach_round_base_revision, teach_round_undo_token
        nonlocal teach_round_undo_revision, teach_round_undo_metadata
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        plan = pending_teach_plan
        outcome = pending_teach_outcome
        dialog = teach_round_dialog
        revision = teach_round_revision
        comparison_baseline = teach_round_comparison_baseline
        if (expected_outcome is not None
                and (outcome is not expected_outcome
                     or dialog is not expected_dialog)):
            return False
        if (teach_round_busy or teach_round_active or outcome is None or plan is None
                or pending_teach_stale or not plan.committable):
            return False
        if dialog is not None:
            try:
                if active_page != "teach" or not dialog.winfo_exists():
                    return False
            except Exception:
                return False
        teach_round_busy = True
        update_teach_supplement_controls()
        try:
            preview = format_teach_append_preview(current_teach_round_state(), plan)
            confirmed = messagebox.askokcancel(
                "Confirm supplementary Teach append",
                f"Review the entire round of {len(outcome.rows)} rows before confirming. "
                "The current table filter does not change the rows included.\n\n" + preview
                + "\n\nConfirm to add these rows to the current local model. "
                "The selected imitation strategy will not change. The new temporal segment is included only if you explicitly selected it.",
                parent=root,
            )
            if (pending_teach_outcome is not outcome
                    or teach_round_dialog is not dialog
                    or teach_round_revision != revision
                    or teach_round_busy is not True
                    or pending_teach_plan is not plan
                    or pending_teach_stale
                    or teach_round_comparison_baseline is not comparison_baseline
                    or (dialog is not None and active_page != "teach")
                    or not teach_round_comparison_baseline_is_current(
                        comparison_baseline, outcome, dialog,
                    )):
                return False
            if confirmed is not True:
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "Teach append was cancelled. The pending round remains reviewable; active learning data was unchanged."
                ))
                return False
            current = current_teach_round_state()
            committed = commit_round_append(current, plan)
            old_metadata = (model_source, model_source_category)
            new_category = aggregate_source_categories(
                item.source_category for item in committed.state.examples
            )
            apply_teach_round_state(
                committed.state, "Unsaved in-app Teach supplement", new_category,
            )
            teach_round_revision = committed.state.revision
            teach_round_undo_token = committed.undo_token
            teach_round_undo_revision = committed.state.revision
            teach_round_undo_metadata = old_metadata
            pending_teach_outcome = None
            pending_teach_plan = None
            pending_teach_stale = False
            teach_round_base_revision = None
            teach_round_temporal_selected = False
            teach_round_comparison_baseline = None
            success_message = (
                f"Added {committed.added_count} reviewed row(s). "
                f"PlayStyle now has {model.sample_count} row(s), with "
                f"{PlayStyle.CAPACITY - model.sample_count} remaining. "
                f"Temporal rows added: {committed.temporal_added}. "
                "The selected imitation strategy was preserved. Undo is available until the next learning-data change."
            )
            run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
            run_teach_round_ui_update(close_teach_round_dialog)
            run_teach_round_ui_update(lambda: teach_round_preview.set(""))
            run_teach_round_ui_update(
                lambda: teach_round_status.set(success_message),
                lambda: status.set(success_message),
            )
            return True
        except Exception as error:
            pending_teach_plan = None
            pending_teach_stale = True
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Teach append failed. The active model, reviewed rows, and selected strategy were kept."
            ), lambda: status.set("Teach append failed; the existing learning data was kept."))
            run_teach_round_ui_update(lambda: teach_round_preview.set(safe_detail))
            return False
        finally:
            teach_round_busy = False
            update_teach_supplement_controls()

    def undo_last_teach_supplement():
        nonlocal teach_round_busy, teach_round_revision
        nonlocal teach_round_undo_token, teach_round_undo_revision, teach_round_undo_metadata
        nonlocal teach_round_temporal_selected
        nonlocal teach_round_comparison_baseline
        if (teach_round_busy or teach_round_active or pending_teach_outcome is not None
                or teach_round_undo_token is None
                or teach_round_undo_revision != teach_round_revision):
            return False
        teach_round_busy = True
        update_teach_supplement_controls()
        token = teach_round_undo_token
        metadata = teach_round_undo_metadata
        revision = teach_round_revision
        try:
            if not messagebox.askyesno(
                    "Undo the latest Teach supplement",
                    "Remove only the most recently appended Teach round and restore the prior local model, "
                    "quality metadata, provenance rows, and temporal checkpoint? The revision will advance "
                    "and this undo cannot be reused.",
                    parent=root,
            ):
                run_teach_round_ui_update(lambda: teach_round_status.set(
                    "Supplement undo was cancelled; the current model and rows were kept."
                ))
                return False
            if (token is not teach_round_undo_token or revision != teach_round_revision
                    or teach_round_undo_revision != teach_round_revision):
                raise ValueError("The supplement undo token is stale")
            restored = undo_round_append(current_teach_round_state(), token)
            source, source_category = metadata or ("Restored in-memory learning data", "unknown")
            apply_teach_round_state(restored, source, source_category)
            teach_round_revision = restored.revision
            teach_round_undo_token = None
            teach_round_undo_revision = None
            teach_round_undo_metadata = None
            teach_round_temporal_selected = False
            teach_round_comparison_baseline = None
            success_message = (
                f"The latest supplement was undone. {model.sample_count} prior row(s) and their reviewed sources were restored. "
                "No session permission was restored."
            )
            run_teach_round_ui_update(lambda: teach_round_temporal_choice.set(False))
            run_teach_round_ui_update(
                lambda: teach_round_status.set(success_message),
                lambda: status.set(success_message),
            )
            return True
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            run_teach_round_ui_update(lambda: teach_round_status.set(
                "Supplement undo failed; the current model and reviewed rows were kept. " + safe_detail
            ), lambda: status.set("Supplement undo failed; the current model and reviewed rows were kept."))
            return False
        finally:
            teach_round_busy = False
            update_teach_supplement_controls()

    def update_monitor_buttons():
        has_target = target is not None and frame is not None
        action_state = one_direction_action_panel.state() if one_direction_action_panel is not None else None
        action_pending = action_state is not None and action_state.pending
        preview_start_button.configure(state="normal" if has_target and not preview_running and not action_pending else "disabled")
        preview_pause_button.configure(state="normal" if preview_running else "disabled")
        preview_stop_button.configure(state="normal" if has_target or preview_running else "disabled")
        if preview_running:
            live_badge.set("●  PREVIEW LIVE")
        elif has_target:
            live_badge.set("●  PREVIEW PAUSED")
        else:
            live_badge.set("●  PREVIEW STOPPED")
        update_screen_review_controls()
        update_local_change_controls()
        update_bar_measurement_controls()
        update_one_direction_controls()
        update_mouse_record_controls()

    export_operation_active = [False]

    def run_one_export_at_a_time(callback):
        @wraps(callback)
        def guarded_export():
            if export_operation_active[0]:
                return None
            export_operation_active[0] = True
            for button in (
                    export_button, learning_export_button, export_comparison_button,
                    visual_export_button, export_numeric_button):
                try:
                    button.configure(state="disabled")
                except Exception:
                    pass
            try:
                return callback()
            finally:
                export_operation_active[0] = False
                if callback.__name__ == "export_numeric_selection":
                    try:
                        numeric_selection_review_choice.set(False)
                    except Exception:
                        pass
                if callback.__name__ == "export_selected":
                    try:
                        export_review_provenance.set(False)
                    except Exception:
                        pass
                try:
                    update_export_button()
                except Exception:
                    pass
                try:
                    update_review_selection_controls(invalidate=False)
                except Exception:
                    pass
                try:
                    visual_export_button.configure(
                        state="normal" if tuple(visual_project.examples) else "disabled",
                    )
                except Exception:
                    pass
        return guarded_export

    def capture_export_context(*, watch_model=False, require_model_alignment=False,
                               watch_visual_tree=False, watch_visual_project=False,
                               watch_examples=False, watch_log=False,
                               watch_export_options=False, watch_pending_teach=False,
                               watch_strategy=False, watch_numeric_selection=False, numeric_epoch_offset=0):
        """Return a digest of the exact live selection without retaining source content."""
        try:
            if root.winfo_exists() != 1:
                return None
            state = {
                "root_identity": id(root),
                "active_page": active_page,
                "learning_tab": learning_tabs.select(),
                "configured_secrets": typed_export_state_digest(
                    tuple(current_configured_secrets()),
                ),
            }
            if watch_numeric_selection:
                state["numeric_selection"] = (
                    numeric_selection_epoch[0] - numeric_epoch_offset, numeric_selection_review_choice.get(), comparison_holdout_snapshot,
                    id(model), teach_round_revision, imitation_strategy.get(),
                )
            if watch_export_options:
                state["export_options"] = (
                    export_training.get(), export_model.get(), export_log.get(),
                    export_review_provenance.get(), export_review_epoch[0],
                    tuple(visual_export_tree.selection())
                    if visual_export_tree is not None else (),
                )
            if watch_examples or watch_model:
                state["review_examples_identity"] = id(review_examples)
                state["review_example_identities"] = tuple(id(item) for item in review_examples)
                state["review_examples"] = typed_export_state_digest(tuple(review_examples))
                state["review_selection"] = tuple(review_tree.selection())
            if watch_model:
                if model is None:
                    return None
                model_rows = learning_model_row_snapshot(model)
                ready, recorded, trained = model_rows
                if require_model_alignment and (
                        ready is not True
                        or not learning_export_rows_align(recorded, trained, review_examples)):
                    return None
                state.update({
                    "model_identity": id(model),
                    "model_type": (type(model).__module__, type(model).__qualname__),
                    "model_rows": typed_export_state_digest(model_rows),
                    "model_quality": typed_export_state_digest(
                        getattr(model, "teach_quality", None),
                    ),
                    "model_source": typed_export_state_digest(
                        (model_source, model_source_category),
                    ),
                    "teach_revision": teach_round_revision,
                    "strategy": imitation_strategy.get() if watch_strategy else None,
                    "review_ledger_identity": id(ai_reviews),
                    "review_ledger": typed_export_state_digest(ai_reviews.records),
                })
                if watch_pending_teach:
                    state["pending_teach"] = typed_export_state_digest((
                        teach_round_active, teach_round_active_id,
                        teach_round_base_revision, pending_teach_outcome,
                        pending_teach_plan, pending_teach_stale,
                    ))
                if watch_strategy and imitation_strategy.get() == "Temporal":
                    if temporal_policy is None:
                        state["temporal_policy_identity"] = None
                        state["temporal_checkpoint"] = None
                    else:
                        state["temporal_policy_identity"] = id(temporal_policy)
                        state["temporal_checkpoint"] = typed_export_state_digest(
                            temporal_policy.to_dict(),
                        )
            if watch_visual_tree:
                selected_names = tuple(visual_export_tree.selection())
                selected_snapshot = visual_project_export_snapshot(
                    visual_projects, selected_names,
                )
                project_rows = []
                for name, rows in selected_snapshot:
                    project = visual_projects[name]
                    project_examples = project.examples
                    if id(project_examples) != id(rows):
                        return None
                    project_rows.append((
                        name, id(project), id(project_examples),
                        typed_export_state_digest(project_examples),
                    ))
                state["visual_tree_identity"] = id(visual_projects)
                state["visual_selection"] = selected_names
                state["visual_projects"] = tuple(project_rows)
            if watch_visual_project:
                project_examples = visual_project.examples
                state["visual_project_identity"] = id(visual_project)
                state["visual_examples_identity"] = id(project_examples)
                state["visual_examples"] = typed_export_state_digest(project_examples)
            if watch_log:
                state["log_lines_identity"] = id(log_lines)
                state["log_lines"] = typed_export_state_digest(tuple(log_lines))
                state["log_review_ledger_identity"] = id(ai_reviews)
                state["log_review_ledger"] = typed_export_state_digest(ai_reviews.records)
            return typed_export_state_digest(state)
        except Exception:
            return None

    def export_context_is_current(watch, expected):
        return expected is not None and capture_export_context(**watch) == expected

    def update_export_button():
        wants_package = export_training.get() or export_model.get()
        package_ready = model is not None and model.ready
        log_ready = bool(log_lines or ai_reviews.records)
        visual_ready = bool(
            visual_export_tree is not None and visual_export_tree.selection()
        )
        review_provenance_choice.configure(
            state="normal" if (wants_package and package_ready and any(
                item.round_completed is not None or item.ai_mode in ("local", "cloud")
                for item in review_examples
            )) or export_review_provenance.get()
            else "disabled",
        )
        requested_ready = (
            (wants_package and package_ready)
            or visual_ready
            or (export_log.get() and log_ready)
        )
        export_button.configure(state="normal" if requested_ready else "disabled")
        learning_export_button.configure(state="normal" if requested_ready else "disabled")
        refresh_learning_summary()

    def refresh_learning_summary():
        sample_count = model.sample_count if model is not None else 0
        ready = model is not None and model.ready
        source = Path(model_source).name if model_source and Path(model_source).name else "in-memory session"
        learning_quality_summary.set(
            format_quality_summary(getattr(model, "teach_quality", None))
        )
        if sample_count == 0:
            learning_summary.set("No samples are stored. Start Teach to record a new in-app Signal Catch demonstration.")
        else:
            readiness = "ready to imitate" if ready else "not ready to imitate (needs at least 12 samples and two actions)"
            learning_summary.set(f"{sample_count} samples · {readiness} · Source: {source}. Screenshots are not stored.")
        if workspace_panel is not None:
            workspace_panel.update_active_model()

    def close_comparison_window():
        nonlocal comparison_window
        if comparison_window is not None:
            try:
                comparison_window.destroy()
            except tk.TclError:
                pass
            comparison_window = None

    def invalidate_comparison_view():
        nonlocal comparison_generation
        comparison_generation += 1
        close_comparison_window()
        comparison_status_hint.set("")

    def show_learning_comparison(title, text):
        nonlocal comparison_window
        close_comparison_window()
        dialog = tk.Toplevel(root)
        comparison_window = dialog
        dialog.title(title)
        dialog.geometry("760x560")
        dialog.minsize(520, 360)
        dialog.transient(root)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(1, weight=1)
        ttk.Label(
            dialog,
            text=("Offline comparison only. Calculations do not replace the active model or strategy. "
                  "Any required teaching stop or preview pause remains in effect."),
            wraplength=720, justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 6))
        body = tk.Text(dialog, wrap="word", width=88, height=25)
        scrollbar = ttk.Scrollbar(dialog, orient="vertical", command=body.yview)
        body.configure(yscrollcommand=scrollbar.set)
        body.grid(row=1, column=0, sticky="nsew", padx=(10, 0), pady=4)
        scrollbar.grid(row=1, column=1, sticky="ns", padx=(0, 10), pady=4)
        body.insert("1.0", text)
        body.configure(state="disabled")
        actions = ttk.Frame(dialog)
        actions.grid(row=2, column=0, columnspan=2, sticky="e", padx=10, pady=(4, 10))
        ttk.Button(actions, text="Close", command=close_comparison_window).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close_comparison_window)
        dialog.bind("<Escape>", lambda _event: close_comparison_window())
        dialog.lift()

    def update_review_selection_controls(*, invalidate=True):
        if invalidate:
            invalidate_comparison_view()
        selected_ids = tuple(review_tree.selection())
        remove_examples_button.configure(
            state="normal" if selected_ids else "disabled",
        )
        export_numeric_button.configure(
            state="normal" if (selected_ids and model is not None and model.ready
                               and not comparison_busy and not teach_round_busy and not teach_round_active
                               and not learning_change_busy[0] and not export_operation_active[0])
            else "disabled",
        )
        reason = comparison_holdout_error(review_examples, selected_ids)
        enabled = reason is None and not comparison_busy
        state = "normal" if enabled else "disabled"
        compare_examples_button.configure(state=state)
        export_comparison_button.configure(state=state)
        load_comparison_button.configure(state="disabled" if comparison_busy else "normal")
        if reason:
            comparison_selection_hint.set(reason)
        else:
            comparison_selection_hint.set(
                "Selected completed rows will be withheld from all training groups and used only as human holdout answers."
            )
        update_historical_controls()

    def poll_comparison_result(token, examples_snapshot, selected_snapshot,
                               summary, dataset_label, dataset, holdout_snapshot):
        nonlocal comparison_busy, comparison_poll_after
        nonlocal historical_comparison_dataset, historical_comparison_examples
        nonlocal historical_comparison_examples_digest
        nonlocal historical_comparison_model, historical_comparison_model_digest
        nonlocal historical_comparison_holdout
        comparison_poll_after = None
        try:
            result_token, report_text, error = comparison_results.get_nowait()
        except Empty:
            if comparison_busy:
                comparison_poll_after = root.after(
                    50,
                    lambda: poll_comparison_result(
                        token, examples_snapshot, selected_snapshot, summary, dataset_label,
                        dataset, holdout_snapshot,
                    ),
                )
            return
        comparison_busy = False
        update_review_selection_controls(invalidate=False)
        current = (
            result_token == token
            and token == comparison_generation
            and tuple(review_examples) == examples_snapshot
            and active_page == "learning_data"
            and learning_tabs.select() == str(learning_content)
            and (selected_snapshot is None or tuple(review_tree.selection()) == selected_snapshot)
            and comparison_holdout_snapshot is holdout_snapshot
        )
        if not current:
            return
        if error:
            clear_historical_session(
                "The comparison did not finish. Run a new comparison before requesting historical review.",
                clear_binding=True,
            )
            comparison_status_hint.set(
                "The offline comparison could not be completed. No active model or strategy was changed. "
                + error
            )
            return
        comparison_status_hint.set("Comparison completed for the current data selection.")
        try:
            rows = learning_model_row_snapshot(model)
            if (model is None or model.ready is not True
                    or not learning_export_rows_align(rows[1], rows[2], examples_snapshot)):
                raise ValueError
            source_imitation_session.invalidate(clear_binding=True)
            if selected_snapshot is None:
                clear_historical_session(
                    "Run a successful comparison with the current completed rows first.",
                    clear_binding=True,
                )
                source_policy_status.set(source_policy_status_text(
                    "Saved comparison data cannot authorize a source preview."
                ))
            else:
                historical_comparison_dataset = dataset
                historical_comparison_examples = tuple(examples_snapshot)
                historical_comparison_examples_digest = typed_export_state_digest(
                    tuple(examples_snapshot),
                )
                historical_comparison_model = model
                historical_comparison_model_digest = typed_export_state_digest(rows)
                historical_comparison_holdout = holdout_snapshot
                clear_historical_candidate(
                    "A completed comparison is ready. Select one unused completed manual direction to review."
                )
                try:
                    source_binding = make_source_policy_binding(
                        examples_snapshot,
                        selected_snapshot,
                        dataset,
                        holdout_snapshot,
                        model,
                        base_strategy=imitation_strategy.get(),
                        examples_digest=typed_export_state_digest(tuple(examples_snapshot)),
                        model_digest=typed_export_state_digest(rows),
                    )
                    source_imitation_session.bind_current_comparison(source_binding)
                    source_policy_status.set(
                        "The current comparison is ready. Choose one recorded input family on Imitate to preview it."
                    )
                except (ValueError, TypeError, RuntimeError, MemoryError):
                    source_imitation_session.invalidate(clear_binding=True)
                    source_policy_status.set(source_policy_status_text(
                        "The current comparison could not authorize a source preview."
                    ))
        except Exception:
            clear_historical_session(
                "The active trained rows could not be matched to the completed comparison. Compare again.",
                clear_binding=True,
            )
        show_learning_comparison("Offline learning comparison", report_text)

    def start_comparison_worker(dataset, summary, dataset_label, *, selected_snapshot=None,
                                holdout_snapshot=None):
        nonlocal comparison_generation, comparison_busy, comparison_poll_after
        if comparison_busy:
            comparison_status_hint.set("A comparison is already running. No second calculation was started.")
            return False
        invalidate_comparison_view()
        clear_source_policy(
            "A new comparison is starting. Run it again before using a source policy.",
            clear_binding=True,
        )
        clear_historical_session(
            "A new comparison is starting. Historical review must use its completed holdout.",
            clear_binding=True,
        )
        token = comparison_generation
        examples_snapshot = tuple(review_examples)
        selected_snapshot = (
            tuple(selected_snapshot) if selected_snapshot is not None else None
        )
        comparison_busy = True
        update_review_selection_controls(invalidate=False)

        def calculate():
            try:
                report = compare_learning_data(dataset)
                report_text = format_comparison_report(
                    report, summary, dataset_label=dataset_label,
                )
                result = (token, report_text, None)
            except Exception as error:
                result = (token, "", f"{type(error).__name__}: {error}")
            try:
                comparison_results.put_nowait(result)
            except Exception:
                pass

        try:
            Thread(target=calculate, daemon=True).start()
        except RuntimeError:
            comparison_busy = False
            update_review_selection_controls(invalidate=False)
            comparison_status_hint.set("The offline comparison could not be started. The active model and strategy were unchanged.")
            return False
        comparison_status_hint.set(
            "Comparison is running locally on an independent data snapshot. The active model is unchanged."
        )
        comparison_poll_after = root.after(
            50,
            lambda: poll_comparison_result(
                token, examples_snapshot, selected_snapshot, summary, dataset_label,
                dataset, holdout_snapshot,
            ),
        )
        return True

    def start_comparison_with_holdout(dataset, summary, dataset_label, *, selected_snapshot=None):
        nonlocal comparison_holdout_snapshot
        try:
            holdout = make_comparison_holdout_from_dataset(dataset)
        except (ValueError, TypeError, RuntimeError, MemoryError):
            comparison_status_hint.set(
                "The human holdout could not be verified. The previous export protection remains in place."
            )
            return False
        if start_comparison_worker(
                dataset, summary, dataset_label, selected_snapshot=selected_snapshot,
                holdout_snapshot=holdout) is not True:
            return False
        comparison_holdout_snapshot = holdout
        numeric_selection_epoch[0] += 1
        return True

    def historical_binding_is_current():
        try:
            if (historical_comparison_dataset is None
                    or historical_comparison_examples is None
                    or historical_comparison_model is None
                    or historical_comparison_model_digest is None
                    or historical_comparison_holdout is None
                    or historical_comparison_holdout is not comparison_holdout_snapshot
                    or active_page != "learning_data"
                    or learning_tabs.select() != str(learning_content)
                    or model is not historical_comparison_model
                    or typed_export_state_digest(tuple(review_examples))
                    != historical_comparison_examples_digest):
                return False
            rows = learning_model_row_snapshot(model)
            return (
                model.ready is True
                and typed_export_state_digest(rows) == historical_comparison_model_digest
                and learning_export_rows_align(rows[1], rows[2], tuple(review_examples))
            )
        except Exception:
            return False

    def historical_local_configuration_is_current(config=None, proof=None):
        config = ai_config if config is None else config
        proof = ai_local_model_proof if proof is None else proof
        return (
            isinstance(config, ProviderConfig)
            and config is ai_config
            and config.provider == "ollama_local"
            and config.mode == "local"
            and config.modality == "text"
            and config.api_key == ""
            and isinstance(proof, VerifiedLocalModel)
            and proof is ai_local_model_proof
            and proof.endpoint == config.endpoint
            and proof.identity.name == config.model
            and proof.modality == "text"
            and "completion" in proof.capabilities
        )

    def update_historical_controls():
        selected_ids = tuple(review_tree.selection())
        current = historical_binding_is_current()
        configured = historical_local_configuration_is_current()
        available = current and not comparison_busy and not export_operation_active[0]
        try:
            historical_request_button.configure(
                state="normal" if available and configured and len(selected_ids) == 1
                and not historical_review_busy else "disabled",
            )
            suggestion_current = (
                available and historical_review_plan is not None
                and historical_review_suggestion is not None
                and selected_ids == (historical_review_plan.candidate_id,)
            )
            historical_adopt_button.configure(
                state="normal" if suggestion_current
                and historical_review_suggestion.eligible_for_adoption
                and not historical_suggestion_adopted
                and not historical_review_busy else "disabled",
            )
            historical_reject_button.configure(
                state="normal" if historical_review_suggestion is not None
                and not historical_review_busy else "disabled",
            )
            historical_export_button.configure(
                state="normal" if suggestion_current
                and historical_comparison_result is not None
                and not historical_review_busy else "disabled",
            )
        except Exception:
            pass

    def _cancel_historical_work(message, *, clear_binding=False):
        nonlocal historical_review_generation, historical_review_busy
        nonlocal historical_review_busy_kind, historical_review_mailbox
        nonlocal historical_review_after, historical_review_plan
        nonlocal historical_review_suggestion, historical_comparison_result
        nonlocal historical_review_results, historical_request_permit
        nonlocal historical_suggestion_adopted
        historical_review_generation += 1
        historical_review_epoch.invalidate()
        permit = historical_request_permit
        historical_request_permit = None
        if permit is not None:
            permit.revoke()
        mailbox = historical_review_mailbox
        if mailbox is not None:
            mailbox.cancel()
            ai_send_gate.revoke(mailbox.request_token)
        historical_review_mailbox = None
        if historical_review_after is not None:
            try:
                root.after_cancel(historical_review_after)
            except Exception:
                pass
        historical_review_after = None
        historical_review_busy = False
        historical_review_busy_kind = None
        historical_review_plan = None
        historical_review_suggestion = None
        historical_comparison_result = None
        historical_suggestion_adopted = False
        historical_review_results = Queue(maxsize=1)
        historical_suggestion_text.set("No local historical suggestion is ready.")
        if message:
            historical_review_status.set(message)
        if clear_binding:
            clear_historical_binding()
        update_historical_controls()
        update_ai_buttons()

    def clear_historical_binding():
        nonlocal historical_comparison_dataset, historical_comparison_examples
        nonlocal historical_comparison_examples_digest, historical_comparison_model
        nonlocal historical_comparison_model_digest, historical_comparison_holdout
        historical_comparison_dataset = None
        historical_comparison_examples = None
        historical_comparison_examples_digest = None
        historical_comparison_model = None
        historical_comparison_model_digest = None
        historical_comparison_holdout = None

    def clear_historical_candidate(message=""):
        _cancel_historical_work(message)

    def clear_historical_session(message="", *, clear_binding=False):
        _cancel_historical_work(message, clear_binding=clear_binding)

    def _selected_historical_row_is_current(plan):
        return (
            historical_binding_is_current()
            and type(plan) is HistoricalReviewPlan
            and historical_review_plan is plan
            and tuple(review_tree.selection()) == (plan.candidate_id,)
        )

    def _finish_historical_request(ticket, mailbox, *, message=None):
        nonlocal historical_review_mailbox, historical_review_busy
        nonlocal historical_review_busy_kind, historical_review_after
        nonlocal historical_request_permit
        if historical_review_mailbox is not mailbox:
            return False
        permit = historical_request_permit
        historical_request_permit = None
        if permit is not None:
            permit.revoke()
        mailbox.cancel()
        ai_send_gate.revoke(mailbox.request_token)
        historical_review_mailbox = None
        historical_review_busy = False
        historical_review_busy_kind = None
        if historical_review_after is not None:
            try:
                root.after_cancel(historical_review_after)
            except Exception:
                pass
        historical_review_after = None
        historical_review_epoch.finish(ticket)
        if message:
            historical_review_status.set(message)
        update_historical_controls()
        update_ai_buttons()
        return True

    def schedule_historical_request_poll(generation, ticket, mailbox, plan, config, proof,
                                        current_request_ui, wait_started_at, wait_selection):
        nonlocal historical_review_after
        callback_id = [None]

        def deliver():
            nonlocal historical_review_after
            if (generation != historical_review_generation
                    or historical_review_after != callback_id[0]):
                return
            historical_review_after = None
            poll_historical_request(
                generation, ticket, mailbox, plan, config, proof,
                current_request_ui, wait_started_at, wait_selection,
            )

        callback_id[0] = root.after(100, deliver)
        historical_review_after = callback_id[0]

    def poll_historical_request(generation, ticket, mailbox, plan, config, proof,
                                current_request_ui, wait_started_at, wait_selection):
        nonlocal historical_review_after, historical_review_suggestion
        if (generation != historical_review_generation
                or historical_review_mailbox is not mailbox
                or historical_review_epoch.current(ticket) is not True):
            return
        if not current_request_ui():
            _finish_historical_request(
                ticket, mailbox,
                message="The selection or request state changed. Any reply was discarded and no data was changed.",
            )
            return
        if historical_request_wait_remaining(
                wait_started_at, monotonic(), wait_selection) <= 0:
            wait_failure_code = (
                HistoricalReviewFailureCode.WAIT_LIMIT if mailbox.send_authorized else
                HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT
            )
            _finish_historical_request(
                ticket, mailbox,
                message=historical_review_failure_message(
                    wait_failure_code,
                ) + " No result will be used.",
            )
            return
        try:
            result_token, result, _observation, error_text = mailbox.take()
        except Empty:
            try:
                schedule_historical_request_poll(
                    generation, ticket, mailbox, plan, config, proof,
                    current_request_ui, wait_started_at, wait_selection,
                )
            except Exception:
                _finish_historical_request(
                    ticket, mailbox,
                    message="The local reply could not be delivered. No data was changed.",
                )
            return
        if (result_token != mailbox.request_token or not current_request_ui()
                or not _selected_historical_row_is_current(plan)):
            _finish_historical_request(
                ticket, mailbox,
                message="The selected row or local model changed. The reply was discarded.",
            )
            return
        if error_text is not None or result is None:
            failure_message = historical_review_failure_message(error_text)
            _finish_historical_request(
                ticket, mailbox,
                message=failure_message + " No data was changed.",
            )
            return
        try:
            row = result.suggestion
            if row is None:
                raise ValueError
            suggestion = validate_historical_suggestion(
                row.action, row.reason, row.confidence, plan=plan,
                configured_secrets=current_configured_secrets(),
            )
        except Exception:
            _finish_historical_request(
                ticket, mailbox,
                message="The local reply could not be verified. No data was changed.",
            )
            return
        if not _finish_historical_request(ticket, mailbox):
            return
        historical_review_suggestion = suggestion
        original_action = {-1: "left", 0: "stay", 1: "right"}.get(
            plan.candidate_row.row[3], "unknown",
        )
        suggested_action = suggestion.action or "unknown"
        threshold = "ready for a separate human adoption decision" if suggestion.eligible_for_adoption else (
            "not eligible for adoption because the reply is unknown or below 0.75 confidence"
        )
        historical_suggestion_text.set(
            f"Original manual direction: {original_action}. Local suggestion: {suggested_action}. "
            f"Confidence: {suggestion.confidence:.2f}. {threshold}.\nReason: {suggestion.reason}"
        )
        historical_review_status.set(
            "The suggestion is not a human label. Adopt it only to compare an isolated copy with the same holdout."
        )
        update_historical_controls()

    def request_historical_review():
        nonlocal ai_request_serial, historical_review_generation
        nonlocal historical_review_busy, historical_review_busy_kind
        nonlocal historical_review_mailbox, historical_review_plan
        nonlocal historical_review_suggestion, historical_comparison_result
        nonlocal historical_review_after, historical_review_results
        nonlocal historical_request_permit, historical_suggestion_adopted
        if (comparison_busy or export_operation_active[0] or teach_round_busy
                or teach_round_active or learning_change_busy[0]
                or ai_worker_busy or ai_review_busy or historical_review_busy):
            historical_review_status.set("Another learning or AI operation is active. No request was started.")
            return
        if not historical_binding_is_current():
            historical_review_status.set("Run a successful comparison with the current completed rows first.")
            update_historical_controls()
            return
        selected_ids = tuple(review_tree.selection())
        if len(selected_ids) != 1:
            historical_review_status.set("Select exactly one completed manual training row.")
            return
        if not historical_local_configuration_is_current():
            historical_review_status.set(
                "Configure and verify one text-only Ollama local model in memory. No other provider can be used here."
            )
            return
        config = ai_config
        proof = ai_local_model_proof
        try:
            plan = prepare_historical_review(
                historical_comparison_dataset, tuple(review_examples), selected_ids[0],
            )
        except (ValueError, TypeError, RuntimeError, MemoryError) as error:
            historical_review_status.set(str(error))
            return
        ai_request_serial += 1
        request_token = ai_request_serial
        ticket = historical_review_epoch.begin()
        if ticket is None:
            historical_review_status.set("A historical review is already open. No second request was started.")
            return
        historical_review_generation += 1
        generation = historical_review_generation
        historical_review_plan = plan
        historical_review_suggestion = None
        historical_comparison_result = None
        historical_suggestion_adopted = False
        historical_review_busy = True
        historical_review_busy_kind = "request"
        historical_review_results = Queue(maxsize=1)
        mailbox = AIRequestMailbox(request_token)
        historical_review_mailbox = mailbox
        pending_wait_selection = None
        wait_selection = None
        historical_suggestion_text.set("Preparing one text-only local request with dx and dy.")
        update_ai_buttons()

        def current_request_ui():
            selected_wait = wait_selection if wait_selection is not None else pending_wait_selection
            return (
                generation == historical_review_generation
                and historical_review_busy is True
                and historical_review_busy_kind == "request"
                and historical_review_mailbox is mailbox
                and historical_review_epoch.current(ticket) is True
                and historical_request_permit is request_permit
                and request_permit.current(
                    request_snapshot, historical_review_epoch, ai_config,
                    ai_local_model_proof, wait_selection=selected_wait,
                )
                and (selected_wait is None or request_permit.wait_selection_current(
                    selected_wait, request_snapshot, request_review,
                    historical_review_epoch, ai_config, ai_local_model_proof,
                    require_started=wait_selection is not None,
                ))
                and _selected_historical_row_is_current(plan)
                and historical_local_configuration_is_current(config, proof)
            )

        def worker_request_is_current():
            return (
                historical_request_wait_remaining(
                    wait_started_at, monotonic(), wait_selection,
                ) > 0
                and request_permit.current(
                    request_snapshot, historical_review_epoch,
                    ai_config, ai_local_model_proof,
                    wait_selection=wait_selection,
                )
                and request_permit.wait_selection_current(
                    wait_selection, request_snapshot, request_review,
                    historical_review_epoch, ai_config, ai_local_model_proof,
                )
            )

        try:
            client = MultimodalClient(config)
            context = plan.context()
            prepared = client.prepare_request(
                None, context, purpose=HISTORICAL_REVIEW_PURPOSE,
            )
            request_snapshot = HistoricalRequestSnapshot(
                generation, request_token, ticket, plan, config, proof,
                prepared.context_json, prepared.body_sha256,
            )
            request_permit = HistoricalRequestPermit(request_snapshot)
            historical_request_permit = request_permit
            request_review = build_request_review(
                prepared, None, config=config, context=context,
                purpose=HISTORICAL_REVIEW_PURPOSE,
                configured_secrets=current_configured_secrets(),
            )
        except Exception:
            _finish_historical_request(
                ticket, mailbox,
                message="The bounded local request could not be prepared. No request was sent.",
            )
            return
        historical_review_status.set(
            "Review the exact dx and dy request. A separate confirmation is required before one local send."
        )
        update_historical_controls()

        def make_historical_wait_selection(review, extended):
            nonlocal pending_wait_selection
            if (wait_selection is not None or pending_wait_selection is not None
                    or not current_request_ui()):
                return None
            selected = request_permit.select_wait(
                request_snapshot, review, historical_review_epoch,
                ai_config, ai_local_model_proof, extended=extended,
            )
            if selected is not None:
                pending_wait_selection = selected
            return selected

        try:
            confirmed = review_ai_request(
                root, request_review, is_current=current_request_ui,
                make_historical_wait_selection=make_historical_wait_selection,
            )
        except Exception:
            confirmed = False
        if (type(confirmed) is not HistoricalWaitSelection
                or confirmed is not pending_wait_selection
                or not current_request_ui()):
            _finish_historical_request(
                ticket, mailbox,
                message="The request was cancelled or became outdated. No suggestion was applied.",
            )
            return
        wait_started_at = monotonic()
        wait_selection = request_permit.activate_wait(
            confirmed, request_snapshot, request_review,
            historical_review_epoch, ai_config, ai_local_model_proof,
            wait_started_at,
        )
        pending_wait_selection = None
        if wait_selection is None or not current_request_ui():
            _finish_historical_request(
                ticket, mailbox,
                message="The selection or request state changed. No request was sent.",
            )
            return
        try:
            ai_send_gate.arm(request_token)
        except Exception:
            _finish_historical_request(
                ticket, mailbox,
                message="The one-request permission could not be prepared. No request was sent.",
            )
            return

        def request_once():
            if not mailbox.claim_worker():
                return
            acquired = ai_transport_slots.acquire(blocking=False)
            if not acquired:
                ai_send_gate.revoke(request_token)
                busy_code = (
                    HistoricalReviewFailureCode.CANCELLED_OR_BUSY.value
                    if historical_request_wait_remaining(
                        wait_started_at, monotonic(), wait_selection,
                    ) > 0 else
                    HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT.value
                )
                mailbox.publish((
                    request_token, None, None, busy_code,
                ))
                return
            try:
                if not worker_request_is_current():
                    raise HistoricalReviewFailure(
                        HistoricalReviewFailureCode.PRE_SEND_STALE,
                    ) from None

                def authorize_once():
                    return mailbox.authorize_send(lambda: (
                        historical_request_wait_remaining(
                            wait_started_at, monotonic(), wait_selection,
                        ) > 0
                        and request_permit.authorize_once(
                            request_snapshot, historical_review_epoch,
                            ai_config, ai_local_model_proof, ai_send_gate,
                            wait_selection=wait_selection,
                        )
                    ))

                result = client.inspect(
                    None, context, confirmed=True,
                    purpose=HISTORICAL_REVIEW_PURPOSE,
                    prepared_request=prepared,
                    preflight_is_current=worker_request_is_current,
                    local_expected_identity=proof.identity,
                    local_expected_endpoint=proof.endpoint,
                    authorize_send=authorize_once,
                    historical_wait_selection=wait_selection,
                )
                entry = (request_token, result, None, None)
            except HistoricalReviewFailure as error:
                ai_send_gate.revoke(request_token)
                failure_code = (
                    HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT
                    if historical_request_wait_remaining(
                        wait_started_at, monotonic(), wait_selection,
                    ) <= 0 and not mailbox.send_authorized else error.code
                )
                entry = (request_token, None, None, failure_code.value)
            except Exception:
                ai_send_gate.revoke(request_token)
                failure_code = (
                    HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT
                    if historical_request_wait_remaining(
                        wait_started_at, monotonic(), wait_selection,
                    ) <= 0 and not mailbox.send_authorized else
                    HistoricalReviewFailureCode.UNKNOWN
                )
                entry = (
                    request_token, None, None, failure_code.value,
                )
            finally:
                ai_transport_slots.release()
            mailbox.publish(entry)

        try:
            schedule_historical_request_poll(
                generation, ticket, mailbox, plan, config, proof,
                current_request_ui, wait_started_at, wait_selection,
            )
            historical_review_status.set(
                "Waiting for one local reply. The transport timeout is "
                f"{wait_selection.transport_timeout_seconds} seconds. "
                f"The app stops waiting after {int(wait_selection.app_wait_limit_seconds)} seconds "
                "and does not retry."
            )
            Thread(target=request_once, daemon=True).start()
        except Exception:
            mailbox.cancel()
            ai_send_gate.revoke(request_token)
            _finish_historical_request(
                ticket, mailbox,
                message="The local request could not start safely. No result was applied.",
            )

    def schedule_historical_comparison_poll(generation, plan, suggestion, reason, queue):
        nonlocal historical_review_after
        callback_id = [None]

        def deliver():
            nonlocal historical_review_after
            if (generation != historical_review_generation
                    or historical_review_after != callback_id[0]):
                return
            historical_review_after = None
            _poll_historical_comparison(generation, plan, suggestion, reason, queue)

        callback_id[0] = root.after(50, deliver)
        historical_review_after = callback_id[0]

    def reject_historical_suggestion():
        if historical_review_suggestion is None:
            historical_review_status.set("There is no current suggestion to reject.")
            return
        clear_historical_candidate("The suggestion was rejected. No learning data changed.")

    def _poll_historical_comparison(generation, plan, suggestion, reason, queue):
        nonlocal historical_review_after, historical_review_busy
        nonlocal historical_review_busy_kind, historical_comparison_result
        nonlocal historical_suggestion_adopted
        if (generation != historical_review_generation
                or historical_review_busy is not True
                or historical_review_busy_kind != "comparison"
                or historical_review_plan is not plan
                or historical_review_suggestion is not suggestion
                or historical_comparison_result is not None
                or not _selected_historical_row_is_current(plan)):
            return
        try:
            result, error = queue.get_nowait()
        except Empty:
            try:
                schedule_historical_comparison_poll(
                    generation, plan, suggestion, reason, queue,
                )
            except Exception:
                _cancel_historical_work(
                    "The comparison result could not be delivered. No source data changed."
                )
            return
        historical_review_busy = False
        historical_review_busy_kind = None
        historical_review_after = None
        if error is not None or not historical_binding_is_current():
            historical_comparison_result = None
            historical_review_status.set(
                "The isolated comparison could not be completed or its data changed. Run a new comparison first."
            )
            update_historical_controls()
            update_ai_buttons()
            return
        historical_comparison_result = result
        historical_suggestion_adopted = True
        historical_review_status.set(
            "The accepted local label appears only in this isolated comparison copy. The active model and original rows are unchanged."
        )
        historical_suggestion_text.set(
            historical_suggestion_text.get() + "\n\n" + format_historical_comparison(result)
        )
        update_historical_controls()
        update_ai_buttons()

    def adopt_historical_suggestion():
        nonlocal historical_review_generation, historical_review_busy
        nonlocal historical_review_busy_kind, historical_comparison_result
        nonlocal historical_review_results
        plan = historical_review_plan
        suggestion = historical_review_suggestion
        generation_before = historical_review_generation
        result_before = historical_comparison_result

        def adoption_is_current():
            return (
                generation_before == historical_review_generation
                and historical_review_busy is False
                and historical_review_busy_kind is None
                and historical_review_plan is plan
                and historical_review_suggestion is suggestion
                and historical_comparison_result is result_before
                and historical_suggestion_adopted is False
                and _selected_historical_row_is_current(plan)
            )

        if (suggestion is None or plan is None
                or suggestion.eligible_for_adoption is not True
                or not adoption_is_current()):
            historical_review_status.set("The suggestion is unavailable or no longer matches the selected row.")
            return
        reason = simpledialog.askstring(
            "Reason for isolated comparison",
            "Enter a short reason for comparing this suggestion. The reason stays in memory and is not saved or exported.",
            parent=root,
        )
        if reason is None:
            historical_review_status.set("Adoption was cancelled. The active model and original rows are unchanged.")
            return
        try:
            validate_historical_adoption_reason(
                reason, configured_secrets=current_configured_secrets(),
            )
        except ValueError:
            historical_review_status.set("The reason could not be shown safely. Nothing was changed.")
            return
        if not adoption_is_current():
            historical_review_status.set("The selected row changed. No comparison label was added.")
            return
        action_text = suggestion.action or "unknown"
        original_action = {-1: "left", 0: "stay", 1: "right"}.get(
            plan.candidate_row.row[3], "unknown",
        )
        confirmed = messagebox.askokcancel(
            "Add one local label to an isolated comparison",
            f"The original manual direction is {original_action}. "
            f"The local suggestion is {action_text} at {suggestion.confidence:.2f} confidence. "
            "Confirm to compare a separate copy with the same human holdout. "
            "The original row, model, strategy and saved learning data will not change.",
            parent=root,
        )
        if confirmed is not True or not adoption_is_current():
            historical_review_status.set("Adoption was cancelled or became outdated. No data changed.")
            return
        try:
            validate_historical_adoption_reason(
                reason, configured_secrets=current_configured_secrets(),
            )
            # Prepare once before scheduling so invalid provenance cannot enter a worker.
            build_historical_comparison(
                plan, suggestion, accepted=True, reason=reason,
                configured_secrets=current_configured_secrets(),
            )
        except (ValueError, TypeError, RuntimeError, MemoryError):
            historical_review_status.set("The isolated label could not be verified. No comparison was run.")
            return
        if not adoption_is_current():
            historical_review_status.set("The suggestion changed before comparison. No data was changed.")
            return
        configured_secrets_snapshot = tuple(current_configured_secrets())
        historical_review_generation += 1
        generation = historical_review_generation
        historical_review_busy = True
        historical_review_busy_kind = "comparison"
        historical_comparison_result = None
        queue = Queue(maxsize=1)
        historical_review_results = queue
        historical_review_status.set("Comparing three isolated groups against the same human holdout…")
        historical_suggestion_text.set(
            historical_suggestion_text.get()
            + "\nAdoption reason for this session: " + reason
        )
        update_historical_controls()
        update_ai_buttons()

        def calculate():
            try:
                result = compare_historical_variants(
                    plan, suggestion, accepted=True, reason=reason,
                    configured_secrets=configured_secrets_snapshot,
                )
                entry = (result, None)
            except Exception:
                entry = (None, "comparison failed")
            try:
                queue.put_nowait(entry)
            except Exception:
                pass

        try:
            schedule_historical_comparison_poll(
                generation, plan, suggestion, reason, queue,
            )
            Thread(target=calculate, daemon=True).start()
        except Exception:
            _cancel_historical_work("The isolated comparison could not start. No source data changed.")

    @run_one_export_at_a_time
    def export_historical_comparison():
        plan = historical_review_plan
        suggestion = historical_review_suggestion
        result = historical_comparison_result
        generation = historical_review_generation

        def export_is_current():
            return (
                plan is not None and suggestion is not None and result is not None
                and generation == historical_review_generation
                and historical_review_plan is plan
                and historical_review_suggestion is suggestion
                and historical_comparison_result is result
                and historical_review_busy is False
                and historical_review_busy_kind is None
                and historical_suggestion_adopted is True
                and _selected_historical_row_is_current(plan)
            )

        if not export_is_current():
            historical_review_status.set("The isolated result is unavailable or outdated. Nothing was exported.")
            return
        try:
            preview = prepare_comparison_preview(result.dataset)
            summary = summarize_comparison_dataset(result.dataset)
            preview_text = format_comparison_package_preview(preview, summary)
        except Exception:
            historical_review_status.set("The comparison package could not be prepared safely. Nothing was exported.")
            return
        if not export_is_current():
            historical_review_status.set("The selected row or comparison changed. Nothing was exported.")
            return
        full_preview = format_historical_comparison(result) + "\n\n" + preview_text
        path = filedialog.asksaveasfilename(
            parent=root, title="Export isolated historical comparison",
            defaultextension=".spcompare.json", confirmoverwrite=False,
            filetypes=[("ShadowPlayer comparison data", "*.spcompare.json")],
        )
        if not export_is_current():
            historical_review_status.set("The selected row or comparison changed. Nothing was exported.")
            return
        if not path:
            historical_review_status.set("Comparison export was cancelled. No file was written.")
            return
        if Path(path).exists():
            historical_review_status.set("That file already exists. Existing files were preserved.")
            return
        if messagebox.askokcancel(
                "Review isolated comparison export",
                f"This file contains the manual training rows, one adopted local label, and the same human holdout.\n\n"
                f"{full_preview}\n\nThe active model and original Teach rows remain unchanged.",
                parent=root) is not True:
            historical_review_status.set("Comparison export was declined. No file was written.")
            return
        if (not export_is_current() or Path(path).exists()
                or hashlib.sha256(preview.data).hexdigest() != preview.sha256
                or len(preview.data) != preview.size_bytes):
            historical_review_status.set("The confirmed data changed or the destination already exists. No file was written.")
            return
        try:
            save_comparison_preview(preview, path)
        except FileExistsError:
            historical_review_status.set("Export refused because the destination already exists. Nothing was overwritten.")
            return
        except Exception:
            historical_review_status.set("Comparison export failed. The original examples and model were preserved.")
            return
        readback = verify_exported_bytes(path, preview.data)
        if readback != "verified":
            historical_review_status.set("The new comparison file could not be byte-verified and was left untouched.")
            return
        if not export_is_current():
            historical_review_status.set("The comparison file was verified, but its selection changed during export.")
            return
        historical_review_status.set(
            f"A new isolated comparison file was saved and verified ({preview.size_bytes:,} bytes, SHA-256 {preview.sha256})."
        )
        comparison_status_hint.set("Saved one isolated local historical comparison. The active model and original rows were unchanged.")

    def compare_selected_examples():
        if comparison_busy or export_operation_active[0]:
            comparison_status_hint.set("A comparison is already running. No second calculation was started.")
            return
        if active_page != "learning_data" or learning_tabs.select() != str(learning_content):
            comparison_status_hint.set("Open the Learning data workspace before starting a comparison.")
            return
        if not prepare_learning_file_dialog():
            return
        watch = {"watch_examples": True, "watch_numeric_selection": True}
        context = capture_export_context(**watch)
        if context is None:
            comparison_status_hint.set("The current examples could not be verified. No comparison was started.")
            return
        selected_ids = tuple(review_tree.selection())
        try:
            dataset, summary = build_comparison_dataset(review_examples, selected_ids)
        except (ValueError, TypeError, RuntimeError) as error:
            comparison_selection_hint.set(str(error))
            comparison_status_hint.set("Comparison was not run. " + str(error))
            return
        if messagebox.askokcancel(
                "Review human holdout comparison",
                "Confirm to compare these rows and exclude their positions from selected numeric exports "
                "for this app session. The active model, review rows and strategy remain unchanged.",
                parent=root,
        ) is not True:
            comparison_status_hint.set("Comparison cancelled. The previous export protection remains in place.")
            return
        if (not export_context_is_current(watch, context)
                or comparison_busy or export_operation_active[0]):
            comparison_status_hint.set("The selection changed. The previous export protection remains in place.")
            return
        start_comparison_with_holdout(
            dataset, summary, "current reviewed examples", selected_snapshot=selected_ids,
        )

    @run_one_export_at_a_time
    def export_comparison_set():
        if comparison_busy:
            comparison_status_hint.set("Wait for the current comparison to finish before exporting.")
            return
        if active_page != "learning_data" or learning_tabs.select() != str(learning_content):
            comparison_status_hint.set("Open the Learning data workspace before exporting a comparison set.")
            return
        watch = {"watch_examples": True}
        before_preflight = capture_export_context(**watch)
        if not prepare_learning_file_dialog():
            return
        if not export_context_is_current(watch, before_preflight):
            comparison_status_hint.set(
                "The selected examples or workspace changed while capture was stopped; no comparison file was exported."
            )
            return
        selected_ids = tuple(review_tree.selection())
        try:
            dataset, summary = build_comparison_dataset(
                review_examples, selected_ids,
            )
            plan = prepare_comparison_preview(dataset)
            preview_text = format_comparison_package_preview(plan, summary)
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            comparison_status_hint.set("Comparison data preview failed; no file was written. " + str(error))
            return
        context = capture_export_context(**watch)
        if not export_context_is_current(watch, context):
            comparison_status_hint.set(
                "The selected examples changed during preview; no comparison file was exported."
            )
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="Export offline comparison data",
            defaultextension=".spcompare.json", confirmoverwrite=False,
            filetypes=[("ShadowPlayer comparison data", "*.spcompare.json")],
        )
        if not export_context_is_current(watch, context):
            comparison_status_hint.set(
                "The selected examples or workspace changed after file selection; no comparison file was exported."
            )
            return
        if not path:
            comparison_status_hint.set("Comparison data export cancelled; no file was written.")
            return
        if Path(path).exists():
            comparison_status_hint.set("That comparison file already exists. Choose a new name; existing files were preserved.")
            return
        confirmed = messagebox.askokcancel(
                "Review comparison data export",
                f"Destination: {Path(path).name}\n\n{preview_text}", parent=root,
        )
        if not export_context_is_current(watch, context):
            comparison_status_hint.set(
                "The selected examples or workspace changed during confirmation; no comparison file was written."
            )
            return
        if confirmed is not True:
            comparison_status_hint.set("Comparison data export declined; no file was written.")
            return
        if (Path(path).exists()
                or not isinstance(getattr(plan, "data", None), bytes)
                or type(getattr(plan, "size_bytes", None)) is not int
                or len(plan.data) != plan.size_bytes
                or hashlib.sha256(plan.data).hexdigest() != getattr(plan, "sha256", None)):
            comparison_status_hint.set(
                "The confirmed comparison snapshot or destination is no longer valid; no file was written."
            )
            return
        try:
            save_comparison_preview(plan, path)
        except FileExistsError:
            comparison_status_hint.set("Export refused because the destination already exists; no file was overwritten.")
            return
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            comparison_status_hint.set("Comparison data export failed; in-memory examples were preserved.")
            return
        readback = verify_exported_bytes(path, plan.data)
        if readback == "unreadable":
            comparison_status_hint.set(
                "The comparison writer returned, but its output could not be read back; it was left untouched."
            )
            return
        if readback == "mismatch":
            comparison_status_hint.set(
                "The comparison writer returned, but its output did not match the reviewed snapshot; it was left untouched."
            )
            return
        if not export_context_is_current(watch, context):
            comparison_status_hint.set(
                "The confirmed comparison file was byte-verified, but the selected examples changed during writing."
            )
            return
        comparison_status_hint.set(
            f"Saved a new local comparison set ({plan.size_bytes:,} bytes). Existing files were not overwritten."
        )

    def load_comparison_set():
        if comparison_busy:
            comparison_status_hint.set("Wait for the current comparison to finish before loading a saved set.")
            return
        if active_page != "learning_data" or learning_tabs.select() != str(learning_content):
            comparison_status_hint.set("Open the Learning data workspace before loading a comparison set.")
            return
        if not prepare_learning_file_dialog():
            return
        previous_epoch = numeric_selection_epoch[0]
        path = filedialog.askopenfilename(
            parent=root, title="Load an offline comparison set",
            filetypes=[("ShadowPlayer comparison data", "*.spcompare.json")],
        )
        if not path:
            comparison_status_hint.set("Comparison data load cancelled; active models and examples were unchanged.")
            return
        try:
            dataset = load_comparison(path)
            plan = prepare_comparison_preview(dataset)
            summary = summarize_comparison_dataset(dataset)
            preview_text = format_comparison_package_preview(plan, summary)
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            comparison_status_hint.set("Comparison data was rejected; active models and examples were unchanged. " + str(error))
            return
        if messagebox.askokcancel(
                "Review saved comparison data",
                f"File: {Path(path).name}\n\n{preview_text}\n\n"
                "Confirm to recalculate this saved dataset and exclude its human holdout positions "
                "from selected numeric exports for this app session. The active model, review rows, "
                "strategy and original file remain unchanged. Teaching and preview remain stopped or paused.",
                parent=root,
        ) is not True:
            comparison_status_hint.set("Saved comparison data was not evaluated; active models and examples were unchanged.")
            return
        if (active_page != "learning_data" or learning_tabs.select() != str(learning_content)
                or comparison_busy or export_operation_active[0]
                or numeric_selection_epoch[0] != previous_epoch):
            comparison_status_hint.set("The workspace changed. The previous export protection remains in place.")
            return
        start_comparison_with_holdout(dataset, summary, "saved comparison data")

    def render_review_examples():
        clear_source_policy(
            "The learning rows changed. Run a new current comparison before using a source policy.",
            clear_binding=True,
        )
        if export_review_provenance.get():
            export_review_epoch[0] += 1
        invalidate_comparison_view()
        clear_historical_session(
            "The learning rows changed. Run a new comparison before historical review.",
            clear_binding=True,
        )
        for iid in review_tree.get_children(""):
            review_tree.delete(iid)
        for item in review_examples:
            temporal = item.temporal_order is not None
            timestamp, dx, dy, action = item.row
            if item.source_category == "reviewed_ai_annotation":
                ai_mode = (
                    item.ai_mode if item.ai_mode in ("local", "cloud", "unknown")
                    else "unknown" if item.ai_mode is None else "invalid"
                )
            else:
                ai_mode = "—"
            strategy = "PlayStyle + Temporal" if temporal else "PlayStyle"
            if item.source_category in HUMAN_SOURCE_CATEGORIES:
                if item.round_completed is True:
                    completion = "Completed"
                elif item.round_completed is False:
                    completion = "Interrupted · Incomplete Teach"
                elif item.round_completed is None:
                    completion = "Not recorded"
                else:
                    completion = "Invalid completion"
                included_in = f"{completion} · {strategy}"
                if item.round_completed is not True:
                    included_in += " · Comparison excluded"
            elif item.source_category == "reviewed_ai_annotation":
                included_in = f"Reviewed AI · {strategy}"
            else:
                included_in = f"Comparison excluded · {strategy}"
            review_tree.insert("", "end", iid=item.example_id, values=(
                item.example_id, item.source_category, ai_mode, included_in,
                f"{timestamp:.6f}", f"{dx:.3f}", f"{dy:.3f}", str(action),
            ))
        incomplete_count = sum(item.source_category in HUMAN_SOURCE_CATEGORIES
                               and item.round_completed is False for item in review_examples)
        unknown_count = sum(item.source_category in HUMAN_SOURCE_CATEGORIES
                            and item.round_completed is None for item in review_examples)
        incomplete_note = (
            f" · {incomplete_count} interrupted Teach row(s)" if incomplete_count else ""
        ) + (f" · {unknown_count} manual row(s) with no recorded completion" if unknown_count else "")
        review_count.set(
            f"{len(review_examples)} numeric example(s) · "
            f"{sum(item.source_category == 'reviewed_ai_annotation' for item in review_examples)} "
            f"reviewed AI label(s){incomplete_note} · screenshots are not stored."
            if review_examples else "No reviewable examples."
        )
        remove_examples_button.configure(state="disabled")
        update_review_selection_controls(invalidate=False)

    def selected_imitation_policy():
        if imitation_strategy.get() == "Temporal":
            return temporal_runtime_policy or UnavailableTemporalPolicy()
        return model

    def set_source_policy_report(text):
        displayed = False
        try:
            source_policy_report.configure(state="normal")
            source_policy_report.delete("1.0", "end")
            if type(text) is str and text:
                source_policy_report.insert("1.0", text)
            displayed = True
        except Exception:
            displayed = False
        finally:
            try:
                source_policy_report.configure(state="disabled")
            except Exception:
                displayed = False
        return displayed

    def source_policy_binding_is_current():
        try:
            binding = source_imitation_session.binding
            if (binding is None
                    or active_page not in ("learning_data", "imitate")
                    or learning_tabs.select() != str(learning_content)
                    or model is not binding.play_style
                    or comparison_holdout_snapshot is not binding.export_holdout
                    or tuple(review_tree.selection()) != binding.selected_ids
                    or imitation_strategy.get() != binding.base_strategy
                    or model is None or model.ready is not True
                    or typed_export_state_digest(tuple(review_examples)) != binding.examples_digest):
                return False
            rows = learning_model_row_snapshot(model)
            return (
                typed_export_state_digest(rows) == binding.model_digest
                and learning_export_rows_align(rows[1], rows[2], tuple(review_examples))
            )
        except Exception:
            return False

    def update_source_policy_controls():
        binding_current = source_policy_binding_is_current()
        worker_active = source_policy_worker_active
        active = source_imitation_session.active_policy is not None
        preview = source_imitation_session.preview
        source_policy_preview_button.configure(
            state="normal" if binding_current and not worker_active and not active else "disabled",
        )
        source_policy_use_button.configure(
            state=("normal" if binding_current and not worker_active and not active
                   and preview is not None and preview.binding is source_imitation_session.binding
                   and preview.plan.ready and preview.comparison.status == "available"
                   else "disabled"),
        )
        source_policy_stop_button.configure(state="normal" if active else "disabled")
        source_policy_cancel_button.configure(state="normal" if worker_active else "disabled")
        source_policy_category.configure(state="readonly" if not active else "disabled")

    def source_policy_category_value():
        label = source_policy_choice.get()
        return next((category for category, text in SOURCE_LABELS.items() if text == label), None)

    def retire_source_policy_request(worker_token=None):
        nonlocal source_policy_worker_active, source_policy_worker_token
        nonlocal source_policy_results, source_policy_poll_after
        current_token = source_policy_worker_token
        if current_token is None or (worker_token is not None and current_token is not worker_token):
            return False
        callback_id = source_policy_poll_after
        source_policy_poll_after = None
        source_policy_worker_active = False
        source_policy_worker_token = None
        source_policy_results = None
        if callback_id is not None:
            try:
                root.after_cancel(callback_id)
            except Exception:
                pass
        return True

    def schedule_source_policy_poll(worker_token, worker_results):
        nonlocal source_policy_poll_after
        callback_id = [None]

        def deliver():
            nonlocal source_policy_poll_after
            if (worker_token is not source_policy_worker_token
                    or worker_results is not source_policy_results
                    or source_policy_poll_after != callback_id[0]):
                return
            source_policy_poll_after = None
            poll_source_policy_result(worker_token, worker_results)

        try:
            callback_id[0] = root.after(50, deliver)
            source_policy_poll_after = callback_id[0]
        except Exception:
            if worker_token is not source_policy_worker_token:
                return False
            source_imitation_session.invalidate(clear_binding=False)
            retire_source_policy_request(worker_token)
            source_policy_status.set(source_policy_status_text(
                "The local preview could not be scheduled. Run a new current comparison before retrying."
            ))
            set_source_policy_report("")
            update_source_policy_controls()
            return False
        return True

    def poll_source_policy_result(worker_token, worker_results):
        if (worker_token is not source_policy_worker_token
                or worker_results is not source_policy_results):
            return
        try:
            outcome = worker_results.get_nowait()
        except Empty:
            with source_policy_worker_lock:
                worker_running = source_policy_worker_running[0]
            if source_policy_worker_active and worker_running:
                schedule_source_policy_poll(worker_token, worker_results)
                return
            if source_policy_worker_active:
                try:
                    outcome = worker_results.get_nowait()
                except Empty:
                    source_imitation_session.invalidate(clear_binding=False)
                    retire_source_policy_request(worker_token)
                    source_policy_status.set(source_policy_status_text(
                        "The local source preview could not be completed. No strategy was changed."
                    ))
                    set_source_policy_report("")
                    update_source_policy_controls()
                    return
        try:
            result_ticket, generation, binding, category, preview, error_code = outcome
        except (TypeError, ValueError):
            source_imitation_session.invalidate(clear_binding=False)
            retire_source_policy_request(worker_token)
            source_policy_status.set(source_policy_status_text(
                "The local source preview returned an unverifiable result. No strategy was changed."
            ))
            set_source_policy_report("")
            update_source_policy_controls()
            return
        retire_source_policy_request(worker_token)
        current = (
            result_ticket is worker_token
            and generation == source_imitation_session.generation
            and binding is source_imitation_session.binding
            and category == source_policy_category_value()
            and active_page == "imitate"
            and source_policy_binding_is_current()
        )
        if not current:
            if source_imitation_session.preview is None:
                source_policy_status.set(source_policy_status_text(
                    "The source preview was cancelled or its comparison changed."
                ))
            update_source_policy_controls()
            return
        if error_code is not None or preview is None:
            source_imitation_session.invalidate(clear_binding=False)
            source_policy_status.set(source_policy_status_text(
                "The local source preview could not be verified. Run a new preview after checking the current comparison."
            ))
            set_source_policy_report("")
            update_source_policy_controls()
            return
        if not source_imitation_session.publish_preview(
                generation, binding, category, preview,
                is_current=source_policy_binding_is_current):
            source_imitation_session.invalidate(clear_binding=False)
            source_policy_status.set(source_policy_status_text(
                "The comparison changed before the preview finished. Run a new current comparison."
            ))
            set_source_policy_report("")
            update_source_policy_controls()
            return
        try:
            report_text = format_source_policy_preview(preview)
        except Exception:
            report_text = None
        if type(report_text) is not str or not set_source_policy_report(report_text):
            source_imitation_session.invalidate(clear_binding=False)
            source_policy_status.set(source_policy_status_text(
                "The source preview could not be displayed and was cleared."
            ))
            set_source_policy_report("")
            update_source_policy_controls()
            return
        source_policy_status.set(
            "Preview complete. Review the row counts and shared holdout before explicitly using this policy."
        )
        update_source_policy_controls()

    def start_source_policy_preview():
        nonlocal source_policy_worker_active, source_policy_worker_token, source_policy_results
        if (source_policy_worker_active or source_imitation_session.active_policy is not None
                or active_page != "imitate" or not source_policy_binding_is_current()):
            source_policy_status.set(source_policy_status_text(
                "A current successful comparison with selected human holdout rows is required."
            ))
            update_source_policy_controls()
            return False
        category = source_policy_category_value()
        try:
            generation, binding, category = source_imitation_session.preview_request(category)
        except (ValueError, TypeError):
            source_policy_status.set(source_policy_status_text(
                "Choose one supported recorded input family after a current comparison."
            ))
            update_source_policy_controls()
            return False
        with source_policy_worker_lock:
            if source_policy_worker_running[0]:
                source_policy_status.set(source_policy_status_text(
                    "The previous local preview is still finishing. Wait before starting another preview."
                ))
                update_source_policy_controls()
                return False
            source_policy_worker_running[0] = True
        worker_token = object()
        worker_results = Queue(maxsize=1)
        source_policy_worker_active = True
        source_policy_worker_token = worker_token
        source_policy_results = worker_results
        source_policy_status.set("Building a read-only local comparison. The active strategy is unchanged.")
        if not set_source_policy_report(""):
            with source_policy_worker_lock:
                source_policy_worker_running[0] = False
            source_imitation_session.invalidate(clear_binding=False)
            retire_source_policy_request(worker_token)
            source_policy_status.set(source_policy_status_text(
                "The source preview could not be displayed and was cleared."
            ))
            update_source_policy_controls()
            return False
        update_source_policy_controls()

        def calculate():
            try:
                result = prepare_source_policy_preview(binding, category)
                outcome = (worker_token, generation, binding, category, result, None)
            except Exception:
                outcome = (worker_token, generation, binding, category, None, "preview_failed")
            try:
                worker_results.put_nowait(outcome)
            except Exception:
                pass
            finally:
                with source_policy_worker_lock:
                    source_policy_worker_running[0] = False

        try:
            Thread(target=calculate, daemon=True).start()
        except Exception:
            with source_policy_worker_lock:
                source_policy_worker_running[0] = False
            source_imitation_session.invalidate(clear_binding=False)
            retire_source_policy_request(worker_token)
            source_policy_status.set(source_policy_status_text(
                "The local comparison could not start. No strategy was changed."
            ))
            update_source_policy_controls()
            return False
        if not schedule_source_policy_poll(worker_token, worker_results):
            return False
        return True

    def cancel_source_policy_preview():
        was_active = source_policy_worker_active
        retire_source_policy_request()
        source_imitation_session.invalidate(clear_binding=False)
        if was_active:
            source_policy_status.set(
                "Preview cancelled. Any result from the current worker will be discarded before it can be used."
            )
        else:
            source_imitation_session.invalidate(clear_binding=False)
            source_policy_status.set(source_policy_status_text("The source preview was cleared."))
        set_source_policy_report("")
        update_source_policy_controls()

    def clear_source_policy(message="", *, clear_binding=True, controller_already_stopped=False):
        active_policy, _previous_policy = source_imitation_session.invalidate(
            clear_binding=clear_binding,
        )
        retire_source_policy_request()
        set_source_policy_report("")
        if active_policy is not None and imitate_controller is not None:
            generation = source_imitation_session.generation
            source_policy_transition_in_progress[0] = True
            try:
                if not controller_policy_matches(imitate_controller, active_policy):
                    raise RuntimeError("The temporary policy is no longer owned by Imitate")
                if not controller_already_stopped:
                    imitate_controller.stop(
                        "The temporary source policy ended. The in-app round was stopped before restoring the selected strategy."
                    )
                target_policy = selected_imitation_policy()
                if not controller_policy_matches(imitate_controller, target_policy):
                    restored = replace_controller_policies_transactionally(
                        ((imitate_controller, target_policy),),
                        is_current=lambda: source_imitation_session.generation == generation,
                    )
                    if not restored:
                        disable_inconsistent_controller(
                            imitate_controller,
                            "The selected strategy could not be restored safely. Reopen Imitate before starting another round.",
                        )
                        source_policy_status.set(
                            "The selected strategy could not be restored safely. Reopen Imitate before starting another round."
                        )
                        update_source_policy_controls()
                        return False
            except Exception:
                disable_inconsistent_controller(
                    imitate_controller,
                    "The selected strategy could not be restored safely. Reopen Imitate before starting another round.",
                )
                source_policy_status.set(
                    "The selected strategy could not be restored safely. Reopen Imitate before starting another round."
                )
                update_source_policy_controls()
                return False
            finally:
                source_policy_transition_in_progress[0] = False
        source_policy_status.set(source_policy_status_text(message) if message else source_policy_status_text())
        update_source_policy_controls()
        return True

    def source_policy_round_stopped(reason):
        if source_policy_transition_in_progress[0] or source_imitation_session.active_policy is None:
            return
        clear_source_policy(
            "Imitate stopped. The selected strategy was restored.",
            clear_binding=False,
            controller_already_stopped=True,
        )

    def activate_source_policy():
        if (imitate_controller is None or active_page != "imitate"
                or source_policy_worker_active or not source_policy_binding_is_current()):
            source_policy_status.set(source_policy_status_text(
                "The comparison or selected input family changed. Run a fresh preview before using it."
            ))
            update_source_policy_controls()
            return False
        preview = source_imitation_session.preview
        generation = source_imitation_session.generation
        binding = source_imitation_session.binding
        base_policy = selected_imitation_policy()

        def is_current():
            return (
                source_imitation_session.generation == generation
                and source_imitation_session.binding is binding
                and source_imitation_session.preview is preview
                and source_policy_category_value() == preview.source_category
                and active_page == "imitate"
                and source_policy_binding_is_current()
            )

        source_policy_transition_in_progress[0] = True
        try:
            activated = source_imitation_session.activate(
                imitate_controller,
                base_policy=base_policy,
                is_current=is_current,
                stop=lambda: (imitate_controller.stop(
                    "The source policy was selected. The current round was stopped before the next round."
                ) is not False),
                replace=lambda controller, candidate, current: replace_controller_policies_transactionally(
                    ((controller, candidate),), is_current=current,
                ) is not False,
            )
        except Exception:
            activated = False
        finally:
            source_policy_transition_in_progress[0] = False
        if not activated:
            source_policy_status.set(source_policy_status_text(
                "The source policy could not be selected safely. The current strategy was kept."
            ))
            update_source_policy_controls()
            return False
        source_policy_status.set(
            "The selected source policy is ready for the next in-app Imitate round. It sends no input by itself."
        )
        update_source_policy_controls()
        return True

    def source_policy_category_changed(_event=None):
        if source_imitation_session.preview is not None or source_imitation_session.active_policy is not None:
            clear_source_policy(
                "The selected input family changed. Preview it again before use.",
                clear_binding=False,
            )
        else:
            retire_source_policy_request()
            source_imitation_session.invalidate(clear_binding=False)
            source_policy_status.set(source_policy_status_text(
                "The selected input family changed. Preview the current comparison to continue."
            ))
            set_source_policy_report("")
            update_source_policy_controls()

    def source_policy_strategy_changed(*_args):
        binding = source_imitation_session.binding
        if binding is not None and imitation_strategy.get() != binding.base_strategy:
            clear_source_policy(
                "The selected PlayStyle or Temporal strategy changed. Run a new comparison before using a source policy.",
                clear_binding=True,
            )

    def update_imitation_strategy_controls():
        temporal_available = temporal_policy is not None
        practice_active = practice_window is not None
        playstyle_strategy_button.configure(
            state="disabled" if practice_active else "normal",
        )
        temporal_strategy_button.configure(
            state=("normal" if temporal_available and not practice_active else "disabled"),
        )
        if imitation_strategy.get() == "Temporal":
            if temporal_available:
                imitation_strategy_status.set(
                    "Temporal imitation is explicitly selected. It uses only sequential, labeled in-app Teach observations; unknown states stop."
                )
            else:
                imitation_strategy_status.set(
                    "Temporal remains selected but is unavailable. Imitate is disabled until a compatible temporal model is loaded; no PlayStyle fallback is used."
                )
        else:
            imitation_strategy_status.set(
                "PlayStyle is explicitly selected. Temporal models are never activated automatically."
            )

    def apply_selected_imitation_policy():
        if imitate_controller is None:
            return
        if source_imitation_session.active_policy is not None:
            clear_source_policy(
                "The selected PlayStyle or Temporal strategy changed. The temporary source policy was removed.",
                clear_binding=True,
            )
        candidate = selected_imitation_policy()
        if imitate_controller.policy is candidate:
            imitate_controller.refresh_policy_state()
            return
        imitate_controller.stop("The selected local strategy changed; the in-app round was stopped.")
        imitate_controller.set_policy(candidate)

    def select_imitation_strategy(strategy):
        if strategy not in ("PlayStyle", "Temporal"):
            imitation_strategy.set("PlayStyle")
            return
        if strategy == "Temporal" and temporal_policy is None:
            imitation_strategy.set("Temporal")
            update_imitation_strategy_controls()
            apply_selected_imitation_policy()
            status.set("Temporal imitation is unavailable. No fallback strategy was selected.")
            return
        imitation_strategy.set(strategy)
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        status.set(f"{strategy} is selected for the next in-app Imitate round.")

    learning_change_busy = [False]

    def guard_learning_change(callback):
        def guarded(*args, **kwargs):
            if learning_change_busy[0] or ai_review_busy or teach_round_busy:
                status.set("A learning update is already in progress. Finish it before starting another.")
                return False
            learning_change_busy[0] = True
            try:
                return callback(*args, **kwargs)
            finally:
                learning_change_busy[0] = False
        return guarded

    def learning_replacement_snapshot():
        controllers = tuple(c for c in (teach_controller, imitate_controller) if c is not None)
        projects = tuple(visual_projects.items())
        visual_state = (
            tuple((name, id(project), tuple(id(row) for row in project.examples))
                  for name, project in projects),
            visual_project_var.get(), id(visual_project), visual_project_number,
        )
        core = typed_export_state_digest((
            id(model), learning_model_row_snapshot(model), getattr(model, "teach_quality", None),
            id(temporal_policy), temporal_policy.to_dict() if temporal_policy is not None else None,
            id(temporal_runtime_policy), id(review_examples), tuple(review_examples),
            model_source, model_source_category, id(ai_reviews), tuple(ai_reviews.records),
            teach_round_revision, id(pending_teach_outcome), pending_teach_outcome,
            id(pending_teach_plan), getattr(pending_teach_plan, "_candidate_fingerprint", None),
            getattr(pending_teach_plan, "_seal", None), pending_teach_stale,
            id(teach_round_undo_token), teach_round_undo_revision, teach_round_undo_metadata,
            teach_round_temporal_selected, id(teach_round_comparison_baseline),
            imitation_strategy.get(), active_page,
            learning_tabs.select(), tuple(review_tree.selection()),
            tuple(id(controller) for controller in controllers),
        ))
        # Retain references only for the lifetime of the operation.
        refs = (model, temporal_policy, temporal_runtime_policy, review_examples, ai_reviews,
                pending_teach_outcome, pending_teach_plan, teach_round_undo_token,
                teach_round_undo_metadata, controllers, projects,
                tuple(tuple(project.examples) for _name, project in projects))
        policies = tuple((controller, controller.policy) for controller in controllers)
        return core, visual_state, refs, policies

    def install_prepared_learning_state(base, *, replacement_model, replacement_temporal,
                                        replacement_examples, source, category, projects=(),
                                        clear_scope=False):
        nonlocal model, temporal_policy, temporal_runtime_policy, review_examples
        nonlocal model_source, model_source_category
        expected_visual = [base[1]]
        candidate_runtime = (
            TemporalPolicyAdapter(replacement_temporal)
            if replacement_temporal is not None else None
        )
        strategy = imitation_strategy.get()
        if strategy not in ("PlayStyle", "Temporal"):
            raise ValueError("The selected imitation strategy is unavailable.")
        updates = []
        if replacement_model is not None:
            if teach_controller is not None:
                updates.append((teach_controller, replacement_model))
            if imitate_controller is not None:
                selected = (replacement_model if strategy == "PlayStyle" else
                            candidate_runtime or UnavailableTemporalPolicy())
                updates.append((imitate_controller, selected))

        def current():
            try:
                now = learning_replacement_snapshot()
                return (now[0] == base[0] and now[1] == expected_visual[0]
                        and not ai_controller_sync_failed[0])
            except Exception:
                return False

        if ai_controller_sync_active[0]:
            raise RuntimeError("Another controller update is already in progress.")
        ai_controller_sync_failed[0] = False
        if not current() or not all(controller_policy_matches(c, p) for c, p in base[3]):
            raise RuntimeError("The learning data changed. Start the operation again.")
        if not stop_active_teach_supplement("The learning update stopped the active Teach supplement."):
            raise RuntimeError("The active Teach supplement could not be stopped.")
        if not current():
            raise RuntimeError("The learning data changed while Teach stopped. Start again.")
        stop_active_practice("invalid")
        for controller in (teach_controller, imitate_controller):
            if controller is not None:
                controller.stop("The learning update stopped the current round.")
        if clear_scope:
            if clear("Learning data is being updated. Select and authorize a window again.") is False:
                raise RuntimeError("The previous scope could not be cleared safely.")
        if not current() or not all(controller_policy_matches(c, p) for c, p in base[3]):
            raise RuntimeError("The learning data changed while the previous scope stopped. Start again.")

        def install_projects():
            old = expected_visual[0]
            names = _install_visual_import(projects)
            expected_entries = old[0] + tuple(
                (name, id(project), tuple(id(row) for row in project.examples))
                for name, project in zip(names, projects)
            )
            expected = (expected_entries, names[0], id(projects[0]), old[3] + len(projects))
            if learning_replacement_snapshot()[1] != expected:
                original_project = next(project for _name, project in base[2][10]
                                        if id(project) == old[2])
                _rollback_visual_import(names, old[1], original_project, old[3], projects)
                raise RuntimeError("The visual projects changed during installation.")
            expected_visual[0] = expected
            return names

        def undo_projects(names):
            original_project = next(project for _name, project in base[2][10]
                                    if id(project) == base[1][2])
            if any(visual_projects.get(name) is not project
                   for name, project in zip(names, projects)):
                raise RuntimeError("A visual project changed before restoration.")
            _rollback_visual_import(names, base[1][1], original_project, base[1][3], projects)

        def publish():
            nonlocal model, temporal_policy, temporal_runtime_policy, review_examples
            nonlocal model_source, model_source_category
            if replacement_model is not None:
                model, temporal_policy, temporal_runtime_policy = (
                    replacement_model, replacement_temporal, candidate_runtime,
                )
                review_examples, model_source, model_source_category = (
                    replacement_examples, source, category,
                )

        ai_controller_sync_quality[0] = getattr(replacement_model or model, "teach_quality", None)
        ai_controller_sync_active[0] = True
        ai_controller_sync_failed[0] = False
        try:
            run_teach_policy_state_sync(
                teach_round_policy_sync,
                lambda: commit_learning_replacement(
                    updates, is_current=current,
                    install=install_projects if projects else None,
                    rollback=undo_projects, publish=publish,
                ),
            )
        finally:
            ai_controller_sync_active[0] = False
            ai_controller_sync_quality[0] = None

    def refresh_committed_learning_state():
        failed = False
        try:
            invalidate_teach_round_state(
                "Learning data changed. Pending supplement plans and undo were invalidated."
            )
        except Exception:
            failed = True
        for refresh in (render_review_examples, update_imitation_strategy_controls,
                        refresh_learning_summary, update_ai_buttons, update_export_button):
            try:
                refresh()
            except Exception:
                failed = True
        if failed:
            status.set("Learning data was updated. Some controls could not refresh. Reopen the page.")
        return not failed

    @guard_learning_change
    def remove_reviewed_examples():
        selected_ids = tuple(review_tree.selection())
        if not selected_ids:
            status.set("Select one or more examples to remove.")
            return False
        try:
            base = learning_replacement_snapshot()
            rebuilt = rebuild_after_removal(
                review_examples, selected_ids, current_play_style=model,
                current_temporal=temporal_policy,
            )
            removed = tuple(item for item in review_examples if item.example_id in selected_ids)
            ai_removed = sum(item.source_category == "reviewed_ai_annotation" for item in removed)
            if not rebuilt.examples:
                description = "the empty, untrained state. Imitate will be disabled."
            elif not rebuilt.play_style.ready:
                description = "an untrained PlayStyle. The remaining examples will be kept."
            else:
                description = "the retrained model."
            confirmed = messagebox.askokcancel(
                "Remove examples and retrain",
                f"Remove {len(removed)} selected rows and replace the local models with {description} "
                f"{ai_removed} reviewed AI labels will be retracted. The session review history remains.",
                parent=root,
            )
            if confirmed is not True:
                status.set("Example removal cancelled. The current rows were kept.")
                return False
            category = aggregate_source_categories(item.source_category for item in rebuilt.examples)
            install_prepared_learning_state(
                base, replacement_model=rebuilt.play_style, replacement_temporal=rebuilt.temporal,
                replacement_examples=rebuilt.examples, source="Retrained from reviewed local examples",
                category=category,
            )
        except ControllerPolicyRollbackError:
            status.set("The update could not be fully restored. Reopen the stopped controller or project.")
            return False
        except (ValueError, RuntimeError, TypeError, MemoryError) as error:
            status.set("Example removal was not applied. " +
                       _safe_configured_text(str(error), current_configured_secrets()))
            return False
        refreshed = refresh_committed_learning_state()
        try:
            if ai_removed:
                append_log_event(
                    f"AI review: user retracted {ai_removed} accepted training label(s). "
                    "The historical review record remains in the session log."
                )
            if refreshed:
                status.set(format_example_removal_status(
                    len(removed), ai_removed, len(review_examples), model.ready,
                    temporal_policy is not None,
                ))
        except Exception:
            status.set("Examples were removed. The status could not refresh. Reopen the page.")
        return True

    def game_demonstration_changed(updated, rows, source_category, *, completed,
                                   sample_sources=(), omitted_count=0, segment_starts=()):
        nonlocal model, temporal_policy, temporal_runtime_policy
        nonlocal review_examples, model_source, model_source_category
        if (type(omitted_count) is not int or omitted_count < 0
                or len(rows) + omitted_count > PlayStyle.CAPACITY
                or type(segment_starts) is not tuple
                or any(type(index) is not int or not 0 <= index < len(rows)
                       for index in segment_starts)
                or any(a >= b for a, b in zip(segment_starts, segment_starts[1:]))
                or (segment_starts and segment_starts[0] != 0)
                or (omitted_count and rows and not segment_starts)
                or len(segment_starts) > omitted_count + 1):
            raise ValueError("Invalid Teach observation segments")
        sources = tuple(sample_sources) if sample_sources else (source_category,) * len(rows)
        if len(sources) != len(rows):
            raise ValueError("Teach sources do not match retained rows")
        category = aggregate_source_categories(sources)
        examples_from_rows(rows, sources, round_completed=completed)
        model = updated
        model_source = (
            None if not rows else
            "Interrupted in-app Teach demonstration" if not completed else
            "Unsaved in-app Teach demonstration" if updated.ready else
            "Unsaved in-app Teach demonstration that is not trained"
        )
        model_source_category = category
        temporal_policy = None
        temporal_indices = ()
        temporal_segments = ()
        if completed and updated.ready and rows and all(type(row[3]) is int for row in rows):
            try:
                starts = set(segment_starts or (0,))
                segment = -1
                segments = []
                for index, source in enumerate(sources):
                    if index in starts or (index and source != sources[index - 1]):
                        segment += 1
                    segments.append(segment)
                temporal_policy = TemporalImitation.fit(rows, segments)
                temporal_indices = tuple(range(len(rows)))
                temporal_segments = tuple(temporal_policy.to_dict()["segments"])
            except ValueError:
                temporal_policy = None
        temporal_runtime_policy = (
            TemporalPolicyAdapter(temporal_policy) if temporal_policy is not None else None
        )
        review_examples = examples_from_rows(
            rows, sources, temporal_indices, temporal_segments, round_completed=completed,
        )
        invalidate_teach_round_state(
            "A regular Teach round changed the learning data. Supplement plans and undo were invalidated."
        )
        render_review_examples()
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        refresh_learning_summary()
        if omitted_count:
            status.set(
                f"Observed {len(rows) + omitted_count} frames. Kept {len(rows)} learning rows. "
                f"Skipped {omitted_count} uncertain intervals."
            )

    def review_examples_for_candidate(candidate):
        if (hasattr(candidate, "play_style")
                and hasattr(candidate, "temporal_policy")
                and (hasattr(candidate, "visual_examples")
                     or hasattr(candidate, "visual_projects"))):
            play_style = candidate.play_style
            rows = play_style.recorded_samples() if play_style is not None else ()
            source = candidate.sample_sources
            temporal_indices = candidate.temporal_indices
            temporal_segments = (
                candidate.temporal_policy.to_dict()["segments"]
                if candidate.temporal_policy is not None else ()
            )
        elif hasattr(candidate, "model") and hasattr(candidate, "temporal_model"):
            rows = candidate.recorded_samples()
            source = candidate.sample_sources
            temporal_indices = candidate.temporal_indices
            temporal_segments = (
                candidate.temporal_model.to_dict()["segments"]
                if candidate.temporal_model is not None else ()
            )
        else:
            rows = candidate.recorded_samples()
            category = getattr(candidate, "source_category", "unknown")
            if type(category) is not str or category not in SOURCE_CATEGORIES:
                category = "unknown"
            source = (category,) * len(rows)
            temporal_indices = ()
            temporal_segments = ()
        examples = examples_from_rows(rows, source, temporal_indices, temporal_segments)
        fields = getattr(candidate, "review_provenance", None)
        if fields is not None:
            if len(fields) != len(examples):
                raise ValueError("Loaded review provenance does not match the learning rows")
            examples = tuple(
                replace(item, round_completed=field[0], ai_mode=field[1])
                for item, field in zip(examples, fields)
            )
        return examples

    def update_ai_scope_summary():
        if frame is None or source_rect is None or source_label is None:
            ai_scope_summary.set("No selected scope. Return to Game Monitor and explicitly allow one window or choose one display region.")
            return
        preview_state = "paused" if not preview_running else "live"
        ai_scope_summary.set(
            f"Selected scope: {source_label} · rectangle {source_rect} · frame {frame_timestamp or 'timestamp unavailable'} · preview {preview_state}. "
            f"The current image is {frame.width}×{frame.height}; {len(vision_masks)} black exclusion mask(s) are applied before vision. "
            "Signal Catch review uses one 480×300 crop; read-only vision can read this bounded selected region (up to 8192 px per side, 16 million pixels, 2 MiB PNG). Each request requires a fresh review and confirmation."
        )

    def current_signal_evidence():
        context = signal_review_context(
            frame, visual_frame_id, visual_frame_captured_at_ms, visual_scope_generation,
            ai_config, target, source_label, source_rect, vision_masks, active_page,
        )
        return current_signal_review_evidence(
            ai_signal_binding, ai_result_request_token, ai_inspection, ai_visual_verification, context,
        )

    def update_ai_buttons():
        inspect_state = (
            "normal" if frame is not None and not ai_worker_busy and not ai_review_busy
            and not historical_review_busy
            else "disabled"
        )
        ai_inspect_button.configure(state=inspect_state)
        ai_page_inspect_button.configure(state=inspect_state)
        read_state = (
            "normal" if frame is not None and not ai_worker_busy and not ai_review_busy
            and not historical_review_busy and ai_config is not None
            and ai_config.modality == "vision" else "disabled"
        )
        ai_read_button.configure(state=read_state)
        ai_page_read_button.configure(state=read_state)
        busy = ai_worker_busy or ai_review_busy or historical_review_busy
        vision_scope_review_check.configure(state="disabled" if busy else "normal")
        ai_page_vision_check.configure(state="disabled" if busy else "normal")
        suggestion = getattr(ai_inspection, "suggestion", None)
        actionable = (
            suggestion is not None and suggestion.action is not None
            and not ai_reviewed and not busy
        )
        accept_state = (
            "normal" if actionable and visual_action_review_is_allowed(
                ai_inspection, ai_visual_verification, current_signal_evidence(),
            ) else "disabled"
        )
        reject_state = "normal" if actionable else "disabled"
        ai_accept_button.configure(state=accept_state)
        ai_page_accept_button.configure(state=accept_state)
        ai_reject_button.configure(state=reject_state)
        ai_page_reject_button.configure(state=reject_state)
        update_ai_scope_summary()
        update_export_button()

    def invalidate_analysis(*, preserve_scene_history=False):
        if (preserve_scene_history is True
                and scene_category_history_opt_in.get() is True
                and scene_history_session[0] is not None
                and scene_history_ticket[0] is None):
            scene_category_history_text.set("")
        else:
            clear_scene_history()
        clear_historical_candidate(
            "AI settings or permission changed. Review the selected row again before sending.",
        )
        if numeric_reading_ticket[0] is not None:
            clear_numeric_reading()
        numeric_history_text.set("")
        nonlocal ai_location_context
        ai_review_epoch.invalidate()
        clear_location_preview()
        ai_location_context = None
        refresh_ai_location_choices()
        nonlocal ai_inspection, ai_observation, ai_visual_verification, ai_reviewed, ai_worker_scope
        nonlocal ai_signal_binding
        nonlocal ai_result_request_token, ai_active_mailbox, ai_worker_busy
        nonlocal ai_worker_token, ai_worker_after, ai_review_token
        active_mailbox = ai_active_mailbox
        request_was_sent = (
            active_mailbox.cancel() if active_mailbox is not None else False
        )
        ai_send_gate.revoke(
            active_mailbox.request_token if active_mailbox is not None else None,
        )
        ai_active_mailbox = None
        ai_worker_busy = False
        ai_worker_token = None
        if ai_worker_after is not None:
            try:
                root.after_cancel(ai_worker_after)
            except Exception:
                pass
        ai_worker_after = None
        session.invalidate()
        ai_worker_scope = None
        ai_result_request_token = None
        # Keep the review lock until its modal callback unwinds in finally.
        ai_review_token = None
        vision_scope_reviewed.set(False)
        analysis_text.set("")
        ai_inspection = ai_observation = None
        ai_visual_verification = None
        ai_signal_binding = None
        ai_reviewed = False
        if request_was_sent:
            ai_text.set("Scope or model configuration changed. A request was authorized for sending and may have reached the provider; any late response will be discarded.")
        else:
            ai_text.set("")
        update_ai_buttons()

    def discard_preview_results():
        with preview_lock:
            while True:
                try:
                    _token, image, _timestamp, _error = preview_results.get_nowait()
                except Empty:
                    return
                if image is not None:
                    image.close()

    def stop_monitoring(paused=False):
        numeric_selection_epoch[0] += 1
        nonlocal preview_stop_event, preview_generation, preview_running
        with preview_lock:
            if preview_stop_event is not None:
                preview_stop_event.set()
            preview_stop_event = None
            preview_running = False
            preview_generation += 1
        preview_poll_loop.cancel()
        discard_preview_results()
        if not paused:
            clear_frame_search("Monitoring stopped. Search results were cleared.")
        if paused and target is not None:
            live_badge.set("●  PREVIEW PAUSED")
        else:
            live_badge.set("●  PREVIEW STOPPED")
        update_monitor_buttons()

    def publish_preview(entry, stop_event):
        return publish_preview_entry(
            preview_results, preview_lock, entry, stop_event, lambda: preview_generation,
        )

    def stop_worker_for_scope_error(token, stop_event, reason):
        return publish_preview_failure(
            preview_results, preview_lock, token, stop_event, reason,
            lambda: preview_generation,
        )

    def _visual_enabled_sources():
        return frozenset(
            source for source, variable in visual_source_vars.items()
            if variable.get() is True
        )

    def _visual_scope_is_current(*, require_region=True):
        return bool(
            active_page == "monitor"
            and frame is not None
            and source_label is not None
            and visual_scope_mode in ("selected_window", "one_shot_region")
            and _current_visual_source_is_current(target, source_label)
            and (not require_region or (
                visual_project.region_selection is not None
                and visual_region_generation == visual_scope_generation
            ))
        )

    def _screen_review_api():
        from shadowplayer_worker.perception import visual_screen_review
        return visual_screen_review

    def _frame_search_live_binding(expected=None, masked_frame=None):
        if (active_page != "monitor" or preview_running
                or not _screen_review_is_authorized() or frame is None
                or visual_frame_captured_at_ms is None):
            raise PermissionError("A paused authorized frame is required")
        if expected is not None and frame is not frame_search_frame:
            raise PermissionError("The retained frame changed")
        rows = _screen_review_project_rows()
        if screen_review_catalog_signature(rows) != screen_review_project_signature:
            raise PermissionError("The visual project data changed")
        selected = tuple(screen_review_project_tree.selection())
        if len(selected) != 1:
            raise PermissionError("Select exactly one fitted visual project")
        try:
            slot = int(selected[0])
        except (TypeError, ValueError, OverflowError):
            raise PermissionError("The visual project selection changed") from None
        row = next((item for item in rows if item[0] == slot), None)
        if row is None or row[3] is None:
            raise PermissionError("The selected visual project is unavailable")
        _slot, _name, project, model, examples, _anchor = row
        if (not isinstance(examples, tuple) or not examples
                or not isinstance(getattr(model, "examples", None), tuple)):
            raise PermissionError("The selected visual project has no fitted examples")
        display_label = frame_search_label_var.get()
        label_choice = frame_search_label_choices.get(display_label)
        if not isinstance(label_choice, tuple) or len(label_choice) != 2:
            raise PermissionError("Choose one currently taught label")
        label_id, label_text = label_choice
        if _contains_configured_secret((label_text,), current_configured_secrets()):
            raise PermissionError("A sensitive label cannot be shown")
        if expected is not None and (
                project is not frame_search_project or model is not frame_search_model
                or label_id != expected.label_id or display_label != frame_search_label):
            raise PermissionError("The project or label selection changed")
        source = target if target is not None else source_label
        identity_frame = masked_frame if masked_frame is not None else frame
        if source is None or identity_frame is None:
            raise PermissionError("The authorized source is unavailable")
        snapshot = frame_search_ui.make_frame_search_snapshot(
            source_generation=visual_scope_generation,
            source=source,
            scope_revision=visual_scope_revision,
            page_revision=frame_search_page_revision,
            frame_id=visual_frame_id,
            captured_at_ms=visual_frame_captured_at_ms,
            masked_frame=identity_frame,
            masks=tuple(vision_masks),
            project_slot=slot,
            project=project,
            model=model,
            label_id=label_id,
        )
        if expected is not None:
            snapshot = replace(snapshot, frame_identity=expected.frame_identity)
        return snapshot, project, model, label_text, display_label

    def _cancel_frame_search_after():
        nonlocal frame_search_after
        pending = frame_search_after
        frame_search_after = None
        if pending is not None:
            try:
                root.after_cancel(pending[1])
            except Exception:
                pass

    def _schedule_frame_search_idle(generation):
        nonlocal frame_search_after
        if frame_search_shutdown or frame_search_after is not None:
            return
        ticket = object()
        try:
            handle = root.after(
                50, lambda expected=generation, marker=ticket:
                poll_frame_search_idle(expected, marker),
            )
        except Exception:
            return
        frame_search_after = (ticket, handle)

    def _schedule_frame_search_poll(token, generation):
        nonlocal frame_search_after
        if frame_search_after is not None:
            _cancel_frame_search_after()
        ticket = object()
        try:
            handle = root.after(
                50, lambda expected_token=token, expected=generation, marker=ticket:
                poll_frame_search(expected_token, expected, marker),
            )
        except Exception:
            clear_frame_search("Search could not be checked safely. No location is shown.")
            return False
        frame_search_after = (ticket, handle)
        return True

    def poll_frame_search_idle(generation, ticket):
        nonlocal frame_search_after
        if (generation != frame_search_generation or frame_search_after is None
                or frame_search_after[0] is not ticket):
            return False
        frame_search_after = None
        try:
            if frame_search_coordinator.busy:
                _schedule_frame_search_idle(generation)
            else:
                update_screen_review_controls()
        except Exception:
            update_screen_review_controls()
        return False

    def clear_frame_search(message="Search result cleared.", *, expected_token=None,
                           expected_generation=None):
        nonlocal frame_search_token, frame_search_generation
        nonlocal frame_search_snapshot, frame_search_frame
        nonlocal frame_search_project, frame_search_model, frame_search_label
        nonlocal frame_search_outcome
        if expected_token is not None and (
                frame_search_token != expected_token
                or frame_search_generation != expected_generation):
            return False
        active_token = frame_search_token
        _cancel_frame_search_after()
        frame_search_generation += 1
        frame_search_token = None
        try:
            if active_token is not None:
                frame_search_coordinator.cancel(active_token)
            else:
                frame_search_coordinator.cancel()
        except Exception:
            pass
        frame_search_snapshot = None
        frame_search_frame = None
        frame_search_project = None
        frame_search_model = None
        frame_search_label = None
        frame_search_outcome = None
        try:
            canvas.delete("frame-search-result")
        except Exception:
            pass
        frame_search_status.set(message)
        try:
            worker_busy = frame_search_coordinator.busy
        except Exception:
            worker_busy = False
        update_screen_review_controls()
        if worker_busy and not frame_search_shutdown:
            _schedule_frame_search_idle(frame_search_generation)
        return True

    def cancel_frame_search():
        if frame_search_token is None:
            return False
        return clear_frame_search(
            "Search cancelled. No location is shown.",
            expected_token=frame_search_token,
            expected_generation=frame_search_generation,
        )

    def _finish_frame_search(token, generation):
        nonlocal frame_search_token, frame_search_generation
        if (frame_search_token != token or frame_search_generation != generation):
            return False
        _cancel_frame_search_after()
        frame_search_token = None
        frame_search_generation += 1
        update_screen_review_controls()
        try:
            if frame_search_coordinator.busy and not frame_search_shutdown:
                _schedule_frame_search_idle(frame_search_generation)
        except Exception:
            pass
        return True

    def start_frame_search():
        nonlocal frame_search_token, frame_search_generation
        nonlocal frame_search_snapshot, frame_search_frame
        nonlocal frame_search_project, frame_search_model, frame_search_label
        nonlocal frame_search_outcome
        if frame_search_shutdown or frame_search_coordinator.busy:
            frame_search_status.set(
                "The previous bounded search is still stopping. No new search was started."
            )
            update_screen_review_controls()
            return False
        clear_frame_search("Preparing one local search on the current paused frame.")
        masked_frame = None
        try:
            preflight, preflight_project, preflight_model, preflight_text, preflight_display = (
                _frame_search_live_binding()
            )
            masked_frame = apply_exclusion_masks(frame, tuple(vision_masks))
            snapshot, project, model, label_text, display_label = _frame_search_live_binding(
                masked_frame=masked_frame,
            )
            if (replace(preflight, frame_identity=snapshot.frame_identity) != snapshot
                    or preflight_project is not project or preflight_model is not model
                    or preflight_text != label_text or preflight_display != display_label):
                raise PermissionError("The frame search selection changed")
            token = frame_search_coordinator.start(snapshot, masked_frame, project, model)
        except Exception:
            if masked_frame is not None:
                try:
                    masked_frame.close()
                except Exception:
                    pass
            clear_frame_search(
                "Search could not start because the frame, project, label or authorization changed. "
                "No location is shown."
            )
            return False
        try:
            masked_frame.close()
        except Exception:
            frame_search_token = token
            frame_search_generation += 1
            generation = frame_search_generation
            clear_frame_search(
                "Search stopped because its temporary frame could not be released.",
                expected_token=token, expected_generation=generation,
            )
            return False
        frame_search_token = token
        frame_search_generation += 1
        generation = frame_search_generation
        frame_search_snapshot = snapshot
        frame_search_frame = frame
        frame_search_project = project
        frame_search_model = model
        frame_search_label = display_label
        frame_search_outcome = None
        frame_search_status.set(
            f"Searching for {display_label} in this paused frame. No action will be sent."
        )
        update_screen_review_controls()
        return _schedule_frame_search_poll(token, generation)

    def poll_frame_search(token, generation, ticket):
        nonlocal frame_search_after, frame_search_outcome
        nonlocal frame_search_snapshot, frame_search_frame
        nonlocal frame_search_project, frame_search_model, frame_search_label
        if (token != frame_search_token or generation != frame_search_generation
                or frame_search_after is None or frame_search_after[0] is not ticket):
            return False
        frame_search_after = None
        expected = frame_search_snapshot
        try:
            live, project, model, label_text, display_label = _frame_search_live_binding(expected)
            if (live != expected or project is not frame_search_project
                    or model is not frame_search_model or display_label != frame_search_label):
                raise PermissionError("The frame search selection changed")
            update = frame_search_coordinator.poll(token, live)
        except Exception:
            clear_frame_search(
                "The frame, project, label or authorization changed. The search result was cleared.",
                expected_token=token, expected_generation=generation,
            )
            return False
        if update is None:
            # The worker can publish between poll() returning None and this callback
            # checking its state. Keep the same live token scheduled and let the
            # coordinator enforce its deadline and worker-exit handling.
            _schedule_frame_search_poll(token, generation)
            return False
        if update.state != "complete" or update.outcome.status == "stale":
            outcome = update.outcome
            if _finish_frame_search(token, generation):
                frame_search_snapshot = None
                frame_search_frame = None
                frame_search_project = None
                frame_search_model = None
                frame_search_label = None
                frame_search_status.set(frame_search_ui.format_outcome_details(outcome))
            return False
        try:
            latest, latest_project, latest_model, _latest_text, latest_display = (
                _frame_search_live_binding(expected)
            )
            if (latest != expected or latest_project is not project
                    or latest_model is not model or latest_display != display_label):
                raise PermissionError("The frame search selection changed")
        except Exception:
            clear_frame_search(
                "The frame, project, label or authorization changed. The search result was cleared.",
                expected_token=token, expected_generation=generation,
            )
            return False
        outcome = update.outcome
        if not _finish_frame_search(token, generation):
            return False
        if outcome.status in ("supported", "unchanged") and outcome.region is not None:
            frame_search_outcome = outcome
            left, top, right, bottom = outcome.region
            frame_search_status.set(
                f"{label_text} is located in frame pixels {left}, {top}, {right}, {bottom}. "
                f"{frame_search_ui.format_outcome_details(outcome)}"
            )
            show()
        else:
            frame_search_snapshot = None
            frame_search_frame = None
            frame_search_project = None
            frame_search_model = None
            frame_search_label = None
            frame_search_status.set(frame_search_ui.format_outcome_details(outcome))
        update_screen_review_controls()
        return False

    def refresh_frame_search_label_choices():
        nonlocal frame_search_label_choices
        clear_frame_search("Project or label choices changed. Choose a label again.")
        frame_search_label_choices = {}
        selected = tuple(screen_review_project_tree.selection())
        if len(selected) == 1:
            try:
                slot = int(selected[0])
            except (TypeError, ValueError, OverflowError):
                slot = None
            row = next((item for item in _screen_review_project_rows()
                        if item[0] == slot), None)
            model = row[3] if row is not None else None
            if model is not None:
                counts = {}
                texts = {}
                for example in model.examples:
                    counts[example.label_id] = counts.get(example.label_id, 0) + 1
                    texts[example.label_id] = example.confirmed_label
                hidden_sensitive = False
                secrets = current_configured_secrets()
                for label_id in sorted(counts):
                    label_text = texts[label_id]
                    if counts[label_id] < MIN_PREDICTION_SUPPORT:
                        continue
                    if _contains_configured_secret((label_text,), secrets):
                        hidden_sensitive = True
                        continue
                    display = f"Label {label_id} · {label_text}"
                    frame_search_label_choices[display] = (label_id, label_text)
                values = tuple(frame_search_label_choices)
                frame_search_label_combo.configure(
                    values=values, state="readonly" if values else "disabled",
                )
                frame_search_label_var.set("")
                if values:
                    frame_search_status.set(
                        "Choose a taught label, then press Search on this frame."
                    )
                elif hidden_sensitive:
                    frame_search_status.set(
                        "A label is unavailable because it matches a configured sensitive value."
                    )
                else:
                    frame_search_status.set(
                        "This project has no label with enough reviewed examples for search."
                    )
                update_screen_review_controls()
                return
        frame_search_label_combo.configure(values=(), state="disabled")
        frame_search_label_var.set("")
        frame_search_status.set(
            "Select exactly one fitted project to choose a taught label for this frame."
        )
        update_screen_review_controls()

    def frame_search_label_changed(_event=None):
        clear_frame_search("Target label changed. Search the current frame again.")
        update_screen_review_controls()

    def update_screen_review_controls():
        selected_count = len(screen_review_project_tree.selection())
        frame_ready = frame is not None and visual_frame_captured_at_ms is not None
        screen_review_preview_button.configure(
            state=("normal" if active_page == "monitor" and frame_ready
                   and 1 <= selected_count <= 8 else "disabled"),
        )
        screen_review_consent_check.configure(
            state="normal" if screen_review_plan is not None else "disabled",
        )
        screen_review_run_button.configure(
            state=("normal" if screen_review_plan is not None
                   and screen_review_confirmed.get() is True
                   and not preview_running and active_page == "monitor" else "disabled"),
        )
        screen_review_clear_button.configure(
            state=("normal" if screen_review_plan is not None or screen_review_snapshots
                   or screen_review_result_tree.get_children("") else "disabled"),
        )
        search_ready = (
            active_page == "monitor" and frame_ready and not preview_running
            and selected_count == 1
            and frame_search_label_var.get() in frame_search_label_choices
            and frame_search_token is None and not frame_search_coordinator.busy
            and not frame_search_shutdown
        )
        frame_search_run_button.configure(
            state="normal" if search_ready else "disabled",
        )
        frame_search_cancel_button.configure(
            state="normal" if frame_search_token is not None else "disabled",
        )
        frame_search_clear_button.configure(
            state="normal" if frame_search_outcome is not None else "disabled",
        )

    def clear_screen_review_appearance():
        nonlocal screen_review_appearance_session, screen_review_appearance_scope
        if screen_review_appearance_session is not None:
            screen_review_appearance_session.clear()
        screen_review_appearance_session = None
        screen_review_appearance_scope = object()

    def invalidate_screen_review(message, *, clear_selection=True, clear_history=True):
        nonlocal visual_scope_revision, screen_review_plan
        nonlocal screen_review_updating_choices
        clear_frame_search(
            "Search cleared because the frame, scope, selection or authorization changed."
        )
        clear_location_preview()
        screen_review_plan = None
        visual_scope_revision += 1
        clear_screen_review_appearance()
        screen_review_confirmed.set(False)
        screen_review_bounds_text.set(
            "No pixel bounds are confirmed. Preview selected project bounds first."
        )
        if clear_history:
            screen_review_snapshots.clear()
            for item_id in screen_review_result_tree.get_children(""):
                screen_review_result_tree.delete(item_id)
        if clear_selection:
            screen_review_updating_choices = True
            try:
                screen_review_project_tree.selection_set(())
            finally:
                screen_review_updating_choices = False
        screen_review_status.set(message)
        update_screen_review_controls()

    def _screen_review_project_rows():
        rows = []
        for slot, (name, project) in enumerate(visual_projects.items(), 1):
            model = project.model
            examples = tuple(project.examples)
            anchor = tuple(model.normalized_region_anchor) if model is not None else ()
            rows.append((slot, name, project, model, examples, anchor))
        return tuple(rows)

    def refresh_screen_review_choices():
        nonlocal screen_review_project_signature, screen_review_projects_by_slot
        nonlocal screen_review_updating_choices
        rows = _screen_review_project_rows()
        signature = screen_review_catalog_signature(rows)
        changed = screen_review_project_signature is not None and signature != screen_review_project_signature
        if changed:
            invalidate_screen_review(
                "Visual project data changed. Review the projects and frame again.",
                clear_selection=True,
            )
        preserved = set(screen_review_project_tree.selection()) if not changed else set()
        screen_review_projects_by_slot = {}
        screen_review_updating_choices = True
        try:
            for item_id in screen_review_project_tree.get_children(""):
                screen_review_project_tree.delete(item_id)
            available = set()
            for slot, name, project, model, examples, anchor in rows:
                screen_review_projects_by_slot[slot] = (name, project, model)
                if model is None:
                    region_text = "Unavailable"
                    availability = "Not fitted; add reviewed examples"
                else:
                    region_text = ", ".join(f"{value:.3f}" for value in anchor)
                    availability = "Available for conservative review"
                    available.add(str(slot))
                screen_review_project_tree.insert(
                    "", "end", iid=str(slot), text=f"Project {slot}",
                    values=(region_text, len(examples), availability),
                )
            retained = tuple(item_id for item_id in preserved if item_id in available)
            if retained:
                screen_review_project_tree.selection_set(retained)
        finally:
            screen_review_updating_choices = False
        screen_review_project_signature = signature
        refresh_frame_search_label_choices()
        update_screen_review_controls()

    def screen_review_selection_changed(_event=None):
        nonlocal screen_review_updating_choices
        if screen_review_updating_choices:
            return
        selected = tuple(screen_review_project_tree.selection())
        if len(selected) > 8:
            screen_review_updating_choices = True
            try:
                screen_review_project_tree.selection_set(())
            finally:
                screen_review_updating_choices = False
            invalidate_screen_review(
                "Select no more than eight visual projects. The selection was cleared.",
                clear_selection=False,
            )
            refresh_frame_search_label_choices()
            return
        unavailable = tuple(
            item_id for item_id in selected
            if (int(item_id) not in screen_review_projects_by_slot
                or screen_review_projects_by_slot[int(item_id)][2] is None)
        )
        if unavailable:
            screen_review_updating_choices = True
            try:
                screen_review_project_tree.selection_remove(*unavailable)
            finally:
                screen_review_updating_choices = False
            screen_review_status.set(
                "Only fitted visual projects can be reviewed. Untrained examples remain available in Learning data."
            )
        invalidate_screen_review(
            "Project selection changed. Preview its exact pixel bounds before review.",
            clear_selection=False,
        )
        refresh_frame_search_label_choices()

    def _selected_screen_review_projects(review_api):
        rows = _screen_review_project_rows()
        signature = screen_review_catalog_signature(rows)
        if signature != screen_review_project_signature:
            refresh_screen_review_choices()
            raise PermissionError(
                "Visual project data changed. Select the current project and preview its bounds again."
            )
        selected = tuple(screen_review_project_tree.selection())
        if not 1 <= len(selected) <= 8:
            raise ValueError("Select one to eight fitted visual projects first")
        live_by_slot = {
            slot: (name, project, model)
            for slot, name, project, model, _examples, _anchor in rows
        }
        selections = []
        for item_id in sorted(selected, key=int):
            slot = int(item_id)
            entry = live_by_slot.get(slot)
            if entry is None or entry[2] is None:
                raise ValueError("A selected visual project is not fitted")
            _name, _project, model = entry
            normalized = tuple(model.normalized_region_anchor)
            pixel_region = review_api.project_region(tuple(frame.size), normalized)
            selections.append(review_api.ScreenReviewSelection(
                slot, pixel_region, normalized, model,
            ))
        return tuple(selections)

    def _current_screen_review_context(selections):
        return make_screen_review_context(
            visual_scope_generation, visual_frame_id, visual_frame_captured_at_ms,
            visual_scope_revision, frame, tuple(vision_masks), selections,
        )

    def _live_screen_review_context(review_api):
        return _current_screen_review_context(
            _selected_screen_review_projects(review_api),
        )

    def _screen_review_is_authorized():
        return bool(
            not preview_running and _visual_scope_is_current(require_region=False)
            and frame is not None and visual_frame_captured_at_ms is not None
        )

    def clear_location_preview():
        nonlocal location_display, location_revision
        location_session.clear()
        location_revision += 1
        previous, location_display = location_display, None
        if previous is not None:
            view = location_views[previous["key"]]
            try:
                view["picture"].configure(image="")
                view["message"].set("Preview closed. Select a reviewed result to locate it.")
            except Exception:
                pass
            previous.pop("photo", None)

    def ai_location_fingerprint():
        return (
            current_reading_scope_key(), visual_frame_id, visual_frame_captured_at_ms,
            id(frame), id(ai_inspection), id(ai_visual_verification),
            ai_result_request_token, id(ai_config),
        )

    def refresh_ai_location_choices():
        rows = (
            tuple(ai_visual_verification.observations)
            if ai_location_context is not None and ai_visual_verification is not None else ()
        )
        for key in ("monitor_ai", "ai"):
            view = location_views[key]
            view["rows"] = rows
            choice = view["selector"]
            choice.configure(values=tuple(
                f"{row.kind.title()} {row.index + 1}" for row in rows
            ))
            choice.set("")
            modality = getattr(ai_inspection, "modality", None)
            message = (
                "Select an observation to locate it." if rows else
                "Text-only requests have no image to locate." if modality == "text" else
                "No usable image observations are available to locate."
            )
            view["message"].set(message)

    def current_location_data(key):
        if (key not in location_views or active_page not in ("monitor", "ai_assist")
                or (key in ("screen", "monitor_ai") and active_page != "monitor")
                or (key == "ai" and active_page != "ai_assist")
                or preview_running or frame is None or visual_frame_captured_at_ms is None
                or visual_scope_mode not in ("selected_window", "one_shot_region")
                or not _current_visual_source_is_current(target, source_label)):
            raise locator.LocatorError("stale")
        if key == "screen":
            selected = tuple(screen_review_result_tree.selection())
            if len(selected) != 1 or not screen_review_snapshots:
                raise locator.LocatorError("no_result")
            snapshot, context = screen_review_snapshots[-1]
            review_api = _screen_review_api()
            if not isinstance(snapshot, review_api.FrameReviewSnapshot):
                raise locator.LocatorError("stale")
            if not screen_review_context_is_current(
                    context, _live_screen_review_context(review_api)):
                raise locator.LocatorError("stale")
            validate_screen_review_snapshot(snapshot, context)
            item = next((row for row in snapshot.items if str(row.slot) == selected[0]), None)
            location = locator.screen_location(
                snapshot, item, source_size=frame.size, masks=tuple(vision_masks),
            )
        else:
            if getattr(ai_inspection, "modality", None) == "text":
                raise locator.LocatorError("text_only")
            if ai_visual_verification is None:
                raise locator.LocatorError("no_result")
            if not ai_visual_verification.observations:
                raise locator.LocatorError("refused")
            if (ai_worker_busy or ai_location_context is None
                    or ai_location_context != ai_location_fingerprint()):
                raise locator.LocatorError("stale")
            view = location_views[key]
            index = view["selector"].current()
            if not 0 <= index < len(view["rows"]):
                raise locator.LocatorError("no_result")
            row = view["rows"][index]
            location = locator.ai_location(
                ai_visual_verification, row, modality=getattr(ai_inspection, "modality", None),
                source_size=frame.size, masks=tuple(vision_masks),
            )
        binding = locator.LocationBinding(
            active_page, visual_scope_generation, visual_scope_revision, visual_frame_id,
            visual_frame_captured_at_ms, id(frame), tuple(frame.size), tuple(vision_masks),
            location.result_identity, location_revision, location.kind, location.index,
        )
        return binding, location

    def location_live_state(key):
        try:
            binding, _location = current_location_data(key)
            return binding, True, True, True
        except Exception:
            return None, False, False, False

    def open_location_preview(key):
        nonlocal location_display
        clear_location_preview()
        view = location_views[key]
        rendered = None
        try:
            binding, location = current_location_data(key)
            ticket = location_session.begin(binding, authorized=True, paused=True, focused=True)
            rendered = locator.render_current_location(
                location_session, ticket, binding, frame, location,
                current_state=lambda: location_live_state(key),
                renderer=lambda image, item: locator.render_location(
                    image, item, max_size=(270, 170) if key == "monitor_ai" else (640, 360),
                ),
            )
            photo_copy = ImageTk.PhotoImage(rendered.image)
            live, authorized, paused, focused = location_live_state(key)
            if not location_session.current(
                    ticket, live, authorized=authorized, paused=paused, focused=focused):
                raise locator.LocatorError("stale")
            location_display = {"key": key, "ticket": ticket, "binding": binding, "photo": photo_copy}
            view["picture"].configure(image=photo_copy)
            view["message"].set(
                locator.describe_location(location)
                + (" The view is cropped to show the selected pixels." if rendered.partial else "")
            )
            live, authorized, paused, focused = location_live_state(key)
            if not location_session.current(
                    ticket, live, authorized=authorized, paused=paused, focused=focused):
                raise locator.LocatorError("stale")
        except Exception as error:
            clear_location_preview()
            message = str(error) if isinstance(error, locator.LocatorError) else (
                "The location preview could not be displayed safely."
            )
            view["message"].set(message)
        finally:
            if rendered is not None:
                rendered.close()

    def check_location_preview():
        if location_display is None:
            return
        live, authorized, paused, focused = location_live_state(location_display["key"])
        if not location_session.current(
                location_display["ticket"], live,
                authorized=authorized, paused=paused, focused=focused):
            clear_location_preview()

    def _screen_review_snapshot_secrets(snapshot):
        labels = [
            item.confirmed_label for item in snapshot.items
            if getattr(item, "review_status", None) == "supported"
        ]
        return _contains_configured_secret(labels, current_configured_secrets())

    def _render_screen_review_snapshot(snapshot, comparison_available, appearance_changes=(),
                                       local_shift=None, shift_status=None, label_history=None):
        for item_id in screen_review_result_tree.get_children(""):
            screen_review_result_tree.delete(item_id)
        counts = (
            f"Frame {snapshot.frame_id} · {snapshot.frame_size[0]}×{snapshot.frame_size[1]} px · "
            f"visible {snapshot.visible_pixels:,} · masked {snapshot.masked_pixels:,} · "
            f"reviewed {snapshot.reviewed_pixels:,} · supported {snapshot.supported_pixels:,} · "
            f"unreviewed {snapshot.unreviewed_pixels:,}"
        )
        lines = [counts, *format_screen_review_label_history(label_history)]
        appearance_by_slot = dict(appearance_changes)
        for item in snapshot.items:
            status_text, label = format_screen_review_item(item)
            if item.distance is None:
                distance = ""
            else:
                distance = f"{item.distance:.3f}"
            changed, appearance = format_screen_review_comparison(
                item, appearance_by_slot.get(item.slot),
            )
            screen_review_result_tree.insert(
                "", "end", iid=str(item.slot),
                values=(
                    f"Project {item.slot} · {item.pixel_region}", status_text,
                    item.support_count, distance, label, changed,
                ),
            )
            lines.append(
                f"Project {item.slot}. {status_text}. {item.support_count} calibrated examples. "
                f"Feature distance {distance or 'unavailable'}. {changed}. {appearance} "
                "The meaning of any pixel change is unknown."
            )
            if status_text == "Manual review · small color detail":
                lines.append(
                    f"Project {item.slot}: pause and check the important content manually. "
                    "For a small color mark, select a smaller authorized region, teach it again, and verify it."
                )
            elif status_text == "Manual review required":
                lines.append(
                    f"Project {item.slot}: pause and check the important content manually before relying on it."
                )
        if len(snapshot.items) == 1:
            if shift_status == "needs_second":
                lines.append("Review a later frame to compare this central 16×16 px area.")
            elif shift_status == "blocked":
                lines.append("Central patch comparison is unavailable because the region overlaps an exclusion.")
            elif shift_status == "too_small":
                lines.append("Central patch comparison needs a region at least 32×32 px.")
            elif local_shift is None:
                lines.append("Central patch shift is unknown. A unique, detailed match within 8 px is required.")
            else:
                dx, dy = local_shift
                lines.append(
                    f"Central patch shift ({dx:+d}, {dy:+d}) px. Positive values mean right and down. "
                    "This compares visible patterns in two reviews. Object identity and motion between frames are unknown."
                )
        comparison = (
            "These two explicit reviews compare only the selected regions. Label and appearance are checked separately."
            if comparison_available else
            "No earlier comparable review is available. Review a later authorized frame to compare."
        )
        screen_review_status.set("\n".join(lines + [comparison]))
        update_screen_review_controls()

    def preview_screen_review_regions():
        nonlocal screen_review_plan
        if preview_running:
            pause_monitoring()
        if not _screen_review_is_authorized():
            clear("Screen review stopped because the current frame or foreground authorization is unavailable.")
            return False
        try:
            review_api = _screen_review_api()
            selections = _selected_screen_review_projects(review_api)
            context = _current_screen_review_context(selections)
            if (not _screen_review_is_authorized()
                    or not screen_review_context_is_current(
                        context, _current_screen_review_context(selections))):
                raise PermissionError("The retained frame changed while project bounds were prepared")
        except ImportError:
            screen_review_status.set(
                "Local screen review is unavailable because its isolated review module is not installed in this build."
            )
            return False
        except (OSError, ValueError, TypeError, RuntimeError, PermissionError) as error:
            safe_detail = _safe_configured_text(str(error), current_configured_secrets())
            invalidate_screen_review(
                "No pixel region was prepared. " + safe_detail, clear_selection=False,
            )
            return False
        screen_review_plan = (context, selections, review_api)
        screen_review_confirmed.set(False)
        bounds = "\n".join(
            f"Project {item.slot}: pixel region {item.pixel_region}, normalized {item.normalized_region}"
            for item in selections
        )
        shift_note = ""
        if len(selections) == 1:
            left, top, right, bottom = selections[0].pixel_region
            blocked = any(left < x1 and x0 < right and top < y1 and y0 < bottom
                          for x0, y0, x1, y1 in context.masks)
            if blocked:
                shift_note = "\nThe region overlaps an exclusion. Central patch comparison is unavailable."
            elif right - left < 32 or bottom - top < 32:
                shift_note = "\nCentral patch comparison needs a region at least 32×32 px."
            else:
                shift_note = (
                    "\nFor this project, compare the 16×16 px square at the center of two confirmed frames. "
                    "The search is limited to 8 px in each direction. Confirm each frame separately. "
                    "The review leaves the frame unchanged."
                )
        screen_review_bounds_text.set(
            f"Current retained frame {context.frame_id} · captured at {context.captured_at_ms} ms "
            f"within this authorized source · {context.frame_size[0]}×{context.frame_size[1]} px.\n{bounds}{shift_note}"
        )
        screen_review_status.set(
            "Bounds only. No pixels have been inspected. Confirm the exact regions to run one local review."
        )
        update_screen_review_controls()
        return True

    def review_screen_frame_once():
        nonlocal screen_review_plan, screen_review_last_attempted_frame
        nonlocal screen_review_appearance_session
        if screen_review_plan is None or screen_review_confirmed.get() is not True:
            invalidate_screen_review(
                "Preview exact pixel bounds and confirm them before inspecting one retained frame.",
                clear_selection=False,
            )
            return False
        context, selections, review_api = screen_review_plan
        attempted = context.frame_id
        if screen_review_last_attempted_frame == attempted:
            invalidate_screen_review(
                "This retained frame was already reviewed. Wait for a later captured frame or select a new authorized image.",
                clear_selection=False,
            )
            return False
        try:
            current_selections = _selected_screen_review_projects(review_api)
            current_context = _current_screen_review_context(current_selections)
            if (not _screen_review_is_authorized()
                    or not screen_review_context_is_current(context, current_context)):
                raise PermissionError("The confirmed frame, scope, masks or projects changed")
        except (OSError, ValueError, TypeError, RuntimeError, PermissionError) as error:
            invalidate_screen_review(
                "The confirmed frame is stale or no longer authorized. "
                + _safe_configured_text(str(error), current_configured_secrets()),
                clear_selection=True,
            )
            if not _visual_scope_is_current(require_region=False):
                clear("Foreground or source authorization expired; select the source again.")
            return False

        screen_review_last_attempted_frame = attempted
        screen_review_plan = None
        screen_review_confirmed.set(False)
        update_screen_review_controls()
        try:
            if screen_review_snapshots:
                _previous_snapshot, previous_context = screen_review_snapshots[-1]
                if not screen_review_contexts_share_scope(previous_context, context):
                    screen_review_snapshots.clear()
                    clear_screen_review_appearance()
                elif not screen_review_contexts_are_comparable(previous_context, context):
                    raise PermissionError("The reviewed frame and capture time must both be newer")
            if screen_review_appearance_session is None:
                screen_review_appearance_session = review_api.ScreenAppearanceSession()
            appearance_session = screen_review_appearance_session
            appearance_scope = screen_review_appearance_scope
            appearance_changes = ()
            local_shift = shift_status = None

            def appearance_is_current():
                return (
                    screen_review_appearance_session is appearance_session
                    and screen_review_appearance_scope is appearance_scope
                    and _screen_review_is_authorized()
                    and screen_review_context_is_current(
                        context, _live_screen_review_context(review_api),
                    )
                )

            def analyze_with_appearance(image, masks, selected, **metadata):
                nonlocal appearance_changes, local_shift, shift_status
                result, appearance_changes = appearance_session.review(
                    image, masks, selected, **metadata, scope_token=appearance_scope,
                    is_current=appearance_is_current, include_displacement=len(selected) == 1,
                )
                local_shift = appearance_session.displacement_for_review(result)
                shift_status = appearance_session.displacement_status_for_review(result)
                return result

            snapshot_result = analyze_authorized_frame_checked(
                analyze_with_appearance, frame, tuple(vision_masks), selections,
                context, lambda: _live_screen_review_context(review_api),
                _screen_review_is_authorized,
            )
            validate_screen_review_snapshot(snapshot_result, context)
            if _screen_review_snapshot_secrets(snapshot_result):
                raise ValueError("A currently configured sensitive value was withheld from screen review")
            comparison_available = False
            label_history = None
            if screen_review_snapshots:
                previous_snapshot, previous_context = screen_review_snapshots[-1]
                if screen_review_contexts_are_comparable(previous_context, context):
                    if _screen_review_snapshot_secrets(previous_snapshot):
                        raise ValueError("A currently configured sensitive value was withheld from comparison")
                    compared = compare_authorized_frames_checked(
                        review_api.compare_authorized_frames,
                        previous_snapshot, snapshot_result, previous_context, context,
                        lambda: _live_screen_review_context(review_api),
                        _screen_review_is_authorized,
                    )
                    validate_screen_review_snapshot(compared, context)
                    if _screen_review_snapshot_secrets(compared):
                        raise ValueError("A currently configured sensitive value was withheld from comparison")
                    label_history = review_api.screen_review_label_history(previous_snapshot, compared)
                    snapshot_result = compared
                    comparison_available = True
                else:
                    screen_review_snapshots.clear()
            if (not _screen_review_is_authorized()
                    or not screen_review_context_is_current(
                        context, _live_screen_review_context(review_api))):
                raise PermissionError("The current source changed before review results could be shown")
            validate_screen_review_appearance(appearance_changes, snapshot_result, comparison_available)
            validate_screen_review_shift(local_shift, snapshot_result, comparison_available, shift_status)
            screen_review_snapshots.append((snapshot_result, context))
            del screen_review_snapshots[:-2]
            _render_screen_review_snapshot(
                snapshot_result, comparison_available, appearance_changes, local_shift, shift_status,
                label_history,
            )
            if not appearance_is_current():
                raise PermissionError("The current source changed while showing the review")
        except Exception as error:
            clear_screen_review_appearance()
            screen_review_snapshots.clear()
            for item_id in screen_review_result_tree.get_children(""):
                screen_review_result_tree.delete(item_id)
            screen_review_status.set(
                "No screen review result was shown. This frame cannot be retried. "
                + _safe_configured_text(str(error), current_configured_secrets())
            )
            if not _visual_scope_is_current(require_region=False):
                clear("Foreground or source authorization expired; screen review data was cleared.")
            update_screen_review_controls()
            return False

        return True

    def update_visual_export_selection_status():
        if visual_export_tree is None:
            return
        selected = tuple(visual_export_tree.selection())
        if selected:
            visual_export_selection_status.set(
                f"{len(selected)} reviewed visual project(s) selected for the next general ZIP export."
            )
        else:
            visual_export_selection_status.set(
                "No visual projects selected for the next general ZIP export."
            )
        update_export_button()

    def render_visual_project_export_choices():
        if visual_export_tree is None:
            return
        selected = set(visual_export_tree.selection())
        for item in visual_export_tree.get_children(""):
            visual_export_tree.delete(item)
        available = set()
        for name, project in visual_projects.items():
            rows = tuple(project.examples)
            if not rows:
                continue
            available.add(name)
            labels = len({row.label_id for row in rows})
            actions = sorted({format_visual_example_action(row.action, row.input_source) for row in rows})
            sources = {}
            for row in rows:
                sources[row.input_source] = sources.get(row.input_source, 0) + 1
            visual_export_tree.insert(
                "", "end", iid=name,
                text=name,
                values=(
                    len(rows), labels,
                    "; ".join(actions[:4]) + (f"; +{len(actions) - 4}" if len(actions) > 4 else ""),
                    ", ".join(f"{source} {count}" for source, count in sorted(sources.items())),
                ),
            )
        retained = tuple(name for name in selected if name in available)
        if retained:
            visual_export_tree.selection_set(retained)
        update_visual_export_selection_status()

    def set_visual_evaluation_status(message):
        replace_text_contents(visual_evaluation_summary, message)

    def show_visual_evaluation_panel():
        visual_review_frame.grid_remove()
        visual_review_actions.grid_remove()
        visual_export_selection.grid_remove()
        visual_evaluation_panel.grid()

    def clear_visual_evaluation(*_args):
        nonlocal visual_evaluation_job
        job, visual_evaluation_job = visual_evaluation_job, None
        if job is not None:
            job["stop"].set()
            if job["after"] is not None:
                try:
                    root.after_cancel(job["after"])
                except tk.TclError:
                    pass
        for item in visual_evaluation_tree.get_children(""):
            visual_evaluation_tree.delete(item)
        set_visual_evaluation_status("Choose a project and review its last segment.")
        visual_evaluation_panel.grid_remove()
        visual_review_frame.grid()
        visual_review_actions.grid()
        visual_export_selection.grid()

    def visual_evaluation_is_current(job):
        if (visual_evaluation_job is not job or job["stop"].is_set()
                or active_page != "learning_data"
                or learning_tabs.select() != str(visual_data_content)
                or visual_project_var.get() != job["name"]
                or visual_project is not job["project"]
                or visual_projects.get(job["name"]) is not job["project"]):
            return False
        current = visual_project.examples
        return len(current) == len(job["rows"]) and all(
            old is new for old, new in zip(job["rows"], current)
        )

    def start_visual_evaluation():
        nonlocal visual_evaluation_job
        clear_visual_evaluation()
        if (active_page != "learning_data"
                or learning_tabs.select() != str(visual_data_content)
                or visual_projects.get(visual_project_var.get()) is not visual_project):
            return
        rows = tuple(visual_project.examples)
        job = {
            "name": visual_project_var.get(), "project": visual_project, "rows": rows,
            "stop": Event(), "queue": Queue(maxsize=1), "after": None,
        }
        visual_evaluation_job = job
        show_visual_evaluation_panel()
        set_visual_evaluation_status("Reviewing the last segment with a temporary model.")
        stop, output = job["stop"], job["queue"]

        def work():
            try:
                result = evaluate_last_segment(rows, cancelled=stop.is_set, include_source_metrics=True)
            except EvaluationCancelled:
                return
            except Exception:
                result = None
            if not stop.is_set():
                output.put_nowait(result)

        def poll():
            if not visual_evaluation_is_current(job):
                if visual_evaluation_job is job:
                    clear_visual_evaluation()
                return
            job["after"] = None
            try:
                result = output.get_nowait()
            except Empty:
                job["after"] = root.after(50, poll)
                return
            if result is None:
                set_visual_evaluation_status("The review could not be completed. Check the project and try again.")
                return
            set_visual_evaluation_status(format_visual_evaluation(result))

            def display_batch(offset=0):
                if not visual_evaluation_is_current(job):
                    if visual_evaluation_job is job:
                        clear_visual_evaluation()
                    return
                job["after"] = None
                for row in result.rows[offset:offset + 64]:
                    label = row.confirmed_label
                    predicted = row.predicted_label
                    secrets = current_configured_secrets()
                    if _contains_configured_secret(label, secrets):
                        label = "Hidden"
                    if predicted is not None and _contains_configured_secret(predicted, secrets):
                        predicted = "Hidden"
                    visual_evaluation_tree.insert("", "end", values=(
                        row.example_id, label, predicted or "No prediction",
                        {"supported": "Supported", "unknown": "Unknown", "conflict": "Conflict",
                         "not_evaluated": "Not evaluated"}.get(row.status, "Not evaluated"),
                        "Not labeled" if row.action is None else "Labeled",
                        "No action" if row.predicted_action is None else "Supported",
                        ("Duplicate with conflicting answers" if row.duplicate_conflict else
                         "Duplicate" if row.duplicate_in_training else "No exact duplicate"),
                    ))
                if offset + 64 < len(result.rows):
                    job["after"] = root.after(1, lambda: display_batch(offset + 64))

            display_batch()

        try:
            Thread(target=work, daemon=True).start()
            job["after"] = root.after(50, poll)
        except (RuntimeError, tk.TclError):
            clear_visual_evaluation()
            show_visual_evaluation_panel()
            set_visual_evaluation_status("The review could not be started.")

    def render_visual_examples():
        clear_visual_evaluation()
        for item_id in visual_review_tree.get_children(""):
            visual_review_tree.delete(item_id)
        for row in visual_project.examples:
            region = ", ".join(f"{value:.3f}" for value in row.normalized_region)
            label = row.confirmed_label
            if _contains_configured_secret(label, current_configured_secrets()):
                label = "[hidden: configured sensitive value]"
            visual_review_tree.insert(
                "", "end", iid=str(row.example_id),
                values=(
                    label, row.input_source,
                    str(row.relative_time_ms),
                    format_visual_example_action(row.action, row.input_source),
                    region, str(row.segment_id),
                ),
            )
        count = len(visual_project.examples)
        if not count:
            visual_project_status.set("No visual examples recorded. Select and authorize a region first.")
        elif visual_project.model is None:
            labels = len({row.label_id for row in visual_project.examples})
            visual_project_status.set(
                f"{count} reviewable visual example(s) · {labels} confirmed label(s) · "
                "not trained; additional examples may be required."
            )
        else:
            visual_project_status.set(
                f"{count} reviewed visual example(s) · local visual model is fitted from these labels. "
                "Predictions remain suggestions only."
            )
        visual_remove_button.configure(state="disabled")
        visual_export_button.configure(state="normal" if count else "disabled")
        render_visual_project_export_choices()
        refresh_screen_review_choices()

    def _visual_action_source_token():
        return {
            "No action": "no_action", "Keyboard": "keyboard",
            "Mouse": "mouse", "Controller": "controller",
        }.get(visual_action_source.get())

    def _visual_scope_or_clear(*, require_region=True):
        if _visual_scope_is_current(require_region=require_region):
            return True
        clear(
            "Visual source authorization is stale, unfocused, or unavailable; "
            "the retained scope was cleared. Select and authorize it again."
        )
        return False

    def clear_visual_prediction(message="No current visual prediction. Preview the authorized region again."):
        nonlocal visual_prediction_token, visual_prediction, visual_prediction_binding
        visual_prediction_token = None
        visual_prediction = None
        visual_prediction_binding = None
        visual_prediction_text.set(message)
        update_one_direction_controls()

    def current_visual_keyboard_suggestion():
        binding = visual_prediction_binding
        token = visual_prediction_token
        if (type(binding) is not tuple or len(binding) != 9
                or type(token) is not object or visual_prediction is None):
            return None
        (project, bound_frame, frame_id, selection, generation, masks,
         chosen, enabled, model) = binding
        if (active_page != "monitor" or preview_running or target is None
                or visual_scope_mode != "selected_window"
                or frame is not bound_frame or visual_frame_id != frame_id
                or project is not visual_project or project.model is not model
                or selection is not project.region_selection
                or generation != visual_scope_generation or masks != tuple(vision_masks)
                or chosen != _visual_action_source_token() or chosen != "keyboard"
                or enabled != _visual_enabled_sources()
                or visual_frame_captured_at_monotonic is None
                or not api_target_is_current(api, target)
                or (not one_direction_focus_handoff[0]
                    and not foreground_application_is_current(api))):
            return None
        return keyboard_direction_suggestion_from_prediction(
            visual_prediction, token, visual_prediction_token, chosen,
        )

    def current_one_direction_context(direction):
        if (type(direction) is not Direction or active_page != "monitor"
                or preview_running or target is None or frame is None
                or source_rect is None or source_size is None
                or visual_scope_mode != "selected_window"
                or visual_frame_captured_at_monotonic is None
                or not api_target_is_current(api, target)
                or (not one_direction_focus_handoff[0]
                    and not foreground_application_is_current(api))):
            return None
        try:
            return build_selected_window_action_context(
                target, frame, tuple(source_rect), tuple(source_size), tuple(vision_masks),
                scope_generation=visual_scope_generation, frame_id=visual_frame_id,
                captured_at=visual_frame_captured_at_monotonic, direction=direction,
            )
        except (AttributeError, TypeError, ValueError, OverflowError):
            return None

    def revoke_one_direction_capabilities(_context):
        one_direction_focus_handoff[0] = True
        try:
            if preview_running:
                stop_monitoring(paused=True)
            invalidate_analysis()
            return preview_running is False
        except Exception:
            return False

    def clear_one_direction_observation():
        message = one_direction_clear_message[0]
        if type(message) is not str or not message:
            message = "The one-time direction ended. The paused frame and its results were cleared."
        try:
            cleared = clear(message, _from_direction_panel=True) is True
        except Exception:
            cleared = False
        one_direction_clear_result[0] = cleared
        one_direction_focus_handoff[0] = False
        try:
            update_one_direction_controls()
        except Exception:
            pass
        return cleared

    def update_one_direction_controls(message=None):
        panel = one_direction_action_panel
        display_only = visual_scope_mode == "one_shot_region"
        if display_only:
            state = None
            hint = "A display image cannot receive a direction. Select and authorize a window instead."
        elif panel is None:
            for button in one_direction_buttons.values():
                button.configure(state="disabled")
            if one_direction_keyboard_button is not None:
                one_direction_keyboard_button.configure(state="disabled")
            if message is not None:
                one_direction_status.set(message)
            return
        else:
            try:
                state = panel.state()
            except Exception:
                state = None
            hint = "The selected-window direction is unavailable. Review the current frame."
        if state is None:
            manual = ()
            suggestion_enabled = False
            if not display_only:
                hint = "The selected-window direction is unavailable. Review the current frame."
        else:
            manual = tuple(direction.value for direction in state.manual_directions)
            suggestion_enabled = state.suggestion_enabled is True
            hint = state.hint
        for label, button in one_direction_buttons.items():
            button.configure(state="normal" if label.lower() in manual else "disabled")
        if one_direction_keyboard_button is not None:
            one_direction_keyboard_button.configure(
                state="normal" if suggestion_enabled else "disabled",
            )
        one_direction_status.set(hint if message is None else message)

    def prepare_selected_window_direction(choice):
        panel = one_direction_action_panel
        if panel is None:
            update_one_direction_controls(
                "Select and authorize a window, then pause its current frame before choosing a direction."
            )
            return
        try:
            if choice == "keyboard":
                prompt = panel.prepare_keyboard_suggestion()
            else:
                prompt = panel.prepare_manual(Direction(choice.lower()))
        except (AttributeError, TypeError, ValueError):
            prompt = None
        if prompt is None:
            update_one_direction_controls(panel.last_message)
            return
        try:
            confirmed = messagebox.askokcancel(
                "Confirm one direction", prompt.confirmation_text,
                parent=root, default=messagebox.CANCEL,
            )
        except Exception:
            panel.cancel(prompt)
            update_monitor_buttons()
            update_one_direction_controls(panel.last_message)
            return
        panel.confirm(prompt, confirmed is True)
        update_monitor_buttons()
        update_one_direction_controls(panel.last_message)

    def visual_input_source_changed(_source=None):
        clear_visual_prediction("Input sources changed. Preview the authorized region again.")
        if visual_project.recorder.state in ("recording", "paused") or visual_teach_consent.get():
            stop_visual_teaching(
                "Input-source selection changed. Select the region and consent again before teaching."
            )
            status.set("Input-source selection changed; teaching stopped and pending inputs were released.")

    def visual_action_source_changed(_event=None):
        clear_visual_prediction("Action source changed. Preview the authorized region again.")
        if visual_project.recorder.state in ("recording", "paused"):
            stop_visual_teaching(
                "Action source changed. Select the region and consent again before teaching."
            )
            status.set("Action source changed; teaching stopped and pending actions were cleared.")

    def visual_consent_changed():
        if not visual_teach_consent.get():
            stop_visual_teaching(
                "Visual teaching consent was withdrawn; the region selection and pending input were cleared."
            )
            status.set("Visual teaching consent withdrawn. Stored examples were kept; no further rows can be added.")
            return
        if not _visual_scope_or_clear(require_region=False):
            visual_teach_consent.set(False)
            return
        if (visual_project.region_selection is None
                or visual_region_generation != visual_scope_generation):
            visual_teach_consent.set(False)
            status.set("Select a visible region before granting session-only teaching consent.")
            return
        status.set(
            "Visual teaching is authorized for this selected region and session only. "
            "Start teaching explicitly to record examples."
        )

    def begin_visual_region_selection():
        nonlocal start, crop_mode, mask_mode, visual_region_mode
        nonlocal narrow_gesture_snapshot, fixed_crop_snapshot
        cancel_bar_measurement_gesture()
        if not _visual_scope_or_clear(require_region=False):
            return
        if preview_running and target is None:
            pause_monitoring()
        stop_visual_teaching(
            "Previous visual region selection was revoked. Select a region and give fresh session consent."
        )
        if frame is None or photo is None:
            status.set("Retain one explicitly authorized image before selecting a visual teaching region.")
            return
        crop_mode = False
        mask_mode = False
        start = None
        narrow_gesture_snapshot = None
        fixed_crop_snapshot = None
        visual_region_mode = True
        invalidate_analysis()
        canvas.focus_set()
        status.set(
            "Drag over one visible region. The outline must stay within this retained image and must not touch a black exclusion mask."
        )

    def visual_alignment_scope():
        context = visual_alignment_context
        if (context is None or context["project"] is not visual_project
                or visual_project.recorder.state != "recording"
                or not visual_teach_consent.get()
                or context["generation"] != visual_scope_generation
                or context["mode"] != visual_scope_mode
                or context["selection"] is not visual_project.region_selection
                or context["source"] != _visual_action_source_token()
                or context["inputs"] != _visual_enabled_sources()
                or context["target_identity"] != id(target)
                or context["source_rect"] != source_rect or context["source_size"] != source_size
                or context["masks"] != tuple(vision_masks)
                or context["origin"] != visual_scope_time_origin
                or not _visual_scope_is_current()):
            return None
        try:
            now_ms = context["origin_ms"] + relative_capture_milliseconds(context["origin"], monotonic())
        except ValueError:
            return None
        return dict(
            source_generation=visual_scope_generation, scope_token=context["token"],
            now_ms=now_ms, scope_current=True, focused=True,
        )

    def clear_visual_alignment():
        nonlocal visual_alignment_context
        context, visual_alignment_context = visual_alignment_context, None
        if context is not None and context["project"].action_alignment.owns(context["ticket"]):
            context["project"].action_alignment.clear()

    def bind_visual_alignment_frame():
        context = visual_alignment_context
        scope = visual_alignment_scope()
        if context is None:
            return False
        if scope is None or frame is None or visual_frame_captured_at_ms is None:
            stop_visual_teaching("The visual scope changed. Select and authorize the region again.")
            return False
        if context["frame_id"] == visual_frame_id:
            return True
        elapsed = visual_frame_captured_at_ms
        captured = context["origin_ms"] + elapsed
        context["frame_id"] = None
        try:
            visual_project.action_alignment.bind_frame(
                context["ticket"], frame_id=visual_frame_id, captured_at_ms=captured,
                frame_elapsed_ms=elapsed, **scope,
            )
        except (ValueError, PermissionError):
            return False
        context["frame_id"] = visual_frame_id
        context["captured"] = captured
        return True

    def begin_visual_alignment(source):
        nonlocal visual_alignment_context
        clear_visual_alignment()
        origin = visual_scope_time_origin
        if type(origin) not in (int, float) or not isfinite(origin) or origin < 0:
            return False
        token = object()
        try:
            ticket = visual_project.begin_action_alignment(
                source, scope_token=token, source_generation=visual_scope_generation,
                now_ms=int(round(origin * 1000)) + relative_capture_milliseconds(origin, monotonic()),
                scope_current=True, focused=True,
            )
        except (ValueError, PermissionError):
            return False
        visual_alignment_context = dict(
            project=visual_project, ticket=ticket, token=token, source=source,
            generation=visual_scope_generation, mode=visual_scope_mode,
            selection=visual_project.region_selection, masks=tuple(vision_masks),
            inputs=_visual_enabled_sources(), target_identity=id(target),
            source_rect=source_rect, source_size=source_size,
            origin=origin, origin_ms=int(round(origin * 1000)), frame_id=None, captured=None,
        )
        return True

    def _visual_keyboard_value():
        left = bool(visual_pressed_keys.intersection({"Left", "a"}))
        right = bool(visual_pressed_keys.intersection({"Right", "d"}))
        neutral = bool(visual_pressed_keys.intersection({"space", "Down"}))
        active = int(left) + int(right) + int(neutral)
        if active != 1:
            return None, active > 1
        return (-1.0 if left else 1.0 if right else 0.0), False

    def visual_key_press(event):
        if (active_page != "monitor" or not visual_keyboard_focus
                or _visual_action_source_token() != "keyboard"
                or visual_project.recorder.state != "recording"):
            return None
        key = getattr(event, "keysym", "")
        if key in ("Return", "KP_Enter"):
            if visual_teach_consent.get() and _visual_scope_or_clear(require_region=True):
                capture_visual_example()
            return "break"
        if key not in ("Left", "Right", "a", "d", "space", "Down"):
            return None
        if key in visual_pressed_keys:
            return "break"
        scope = visual_alignment_scope()
        context = visual_alignment_context
        if scope is None or context is None:
            return "break"
        visual_pressed_keys.add(key)
        try:
            if visual_scope_mode == "one_shot_region":
                value, conflict = _visual_keyboard_value()
                if conflict or value is None or context["frame_id"] != visual_frame_id:
                    visual_project.action_alignment.clear_input_evidence(context["ticket"])
                else:
                    visual_project.action_alignment.mark_frame(
                        context["ticket"], value, frame_id=visual_frame_id,
                        captured_at_ms=context["captured"], **scope,
                    )
            else:
                visual_project.action_alignment.keyboard_event(
                    context["ticket"], key, True, **scope,
                )
        except (ValueError, PermissionError):
            status.set("The keyboard action could not be aligned with the displayed frame.")
        return "break"

    def visual_key_release(event):
        key = getattr(event, "keysym", "")
        visual_pressed_keys.discard(key)
        context = visual_alignment_context
        scope = visual_alignment_scope()
        if context is not None and scope is not None and context["source"] == "keyboard":
            if visual_scope_mode == "one_shot_region":
                visual_project.action_alignment.clear_input_evidence(context["ticket"])
            else:
                try:
                    visual_project.action_alignment.keyboard_event(
                        context["ticket"], key, False, **scope,
                    )
                except (ValueError, PermissionError):
                    pass
        return "break" if visual_keyboard_focus else None

    def visual_canvas_focus_in(_event=None):
        nonlocal visual_keyboard_focus
        visual_keyboard_focus = True

    def visual_canvas_focus_out(_event=None):
        nonlocal visual_keyboard_focus
        visual_keyboard_focus = False
        visual_pressed_keys.clear()
        context = visual_alignment_context
        if context is not None and context["source"] == "keyboard":
            visual_project.action_alignment.clear_input_evidence(context["ticket"])
            status.set("Keyboard focus left the preview. The pending keyboard action was cleared.")
        clear_visual_prediction("No current visual prediction. Focus the authorized preview to continue.")

    def set_visual_action(action, source):
        context = visual_alignment_context
        scope = visual_alignment_scope()
        if (context is None or scope is None or context["source"] != source
                or context["frame_id"] != visual_frame_id):
            status.set("Select and authorize a current visual frame before marking its action.")
            return
        try:
            marked = visual_project.action_alignment.mark_frame(
                context["ticket"], action, frame_id=visual_frame_id,
                captured_at_ms=context["captured"], **scope,
            )
        except (ValueError, PermissionError):
            marked = False
        if marked:
            status.set("The action is marked for this displayed frame. Record it explicitly to keep the label.")
        else:
            status.set("The displayed frame is no longer current. Mark a new frame.")

    def mark_visual_controller_frame():
        context = visual_alignment_context
        scope = visual_alignment_scope()
        if (context is None or scope is None or context["source"] != "controller"
                or visual_scope_mode != "one_shot_region"
                or context["frame_id"] != visual_frame_id or visual_controller_session is None):
            status.set("Select the controller and authorize a single image before marking it.")
            return
        session = visual_controller_session
        try:
            value = session.poll(focused=True)
            if context is not visual_alignment_context or session is not visual_controller_session:
                return
            if session.selected_sources_are_unavailable:
                raise PermissionError("The selected controller became unavailable")
            if value is None:
                visual_project.action_alignment.clear_input_evidence(context["ticket"])
                status.set("The controller has no available value for this image.")
                return
            set_visual_action(value, "controller")
        except (OSError, ValueError, RuntimeError, PermissionError):
            if context is visual_alignment_context and session is visual_controller_session:
                stop_visual_teaching("The selected controller became unavailable. Select and authorize the region again.")

    def refresh_visual_controller_sample(context, session):
        if (context is None or context is not visual_alignment_context
                or session is None or session is not visual_controller_session):
            return False
        scope = visual_alignment_scope()
        if scope is None:
            stop_visual_teaching("The visual scope changed. Select and authorize the region again.")
            return False
        try:
            value = session.poll(focused=True)
            if session.selected_sources_are_unavailable:
                raise PermissionError("The selected controller became unavailable")
            if context is not visual_alignment_context or session is not visual_controller_session:
                return False
            scope = visual_alignment_scope()
            if scope is None:
                stop_visual_teaching("The visual scope changed. Select and authorize the region again.")
                return False
            visual_project.action_alignment.controller_sample(context["ticket"], value, **scope)
            return True
        except (OSError, ValueError, RuntimeError, PermissionError):
            if context is visual_alignment_context and session is visual_controller_session:
                stop_visual_teaching("The selected controller became unavailable. No action was recorded.")
            return False

    def poll_visual_controller(context, session):
        nonlocal visual_controller_after
        if (context is None or context is not visual_alignment_context
                or session is not visual_controller_session):
            return
        visual_controller_after = None
        if not refresh_visual_controller_sample(context, session):
            return
        if context is visual_alignment_context and session is visual_controller_session:
            visual_controller_after = root.after(50, lambda: poll_visual_controller(context, session))

    def _start_visual_controller(*, continuous):
        nonlocal visual_controller_session
        if _visual_action_source_token() != "controller":
            return True
        if "controller" not in _visual_enabled_sources():
            status.set("Select Controller in Input sources before choosing Controller as the action source.")
            return False
        session = InputDeviceSession()
        try:
            session.configure((JOYSTICK_SOURCES[0],))
            value = session.poll(focused=True)
            if session.selected_sources_are_unavailable:
                raise PermissionError("The selected controller became unavailable")
            visual_controller_session = session
            context = visual_alignment_context
            scope = visual_alignment_scope()
            if context is None or scope is None:
                raise PermissionError("The visual action scope changed")
            if visual_scope_mode == "selected_window":
                visual_project.action_alignment.controller_sample(context["ticket"], value, **scope)
            return True
        except (OSError, ValueError, RuntimeError, PermissionError):
            session.stop()
            visual_controller_session = None
            stop_visual_teaching("The selected controller is unavailable. Select and authorize the region again.")
            status.set("Controller input could not be read. Teaching stopped.")
            return False

    def start_visual_teaching():
        if not visual_teach_consent.get():
            status.set("Select the visual teaching consent before starting this session.")
            return
        if not _visual_scope_or_clear(require_region=True):
            return
        if visual_project.recorder.state == "recording":
            status.set("Visual teaching is already recording. Use Pause or Stop explicitly.")
            return
        source = _visual_action_source_token()
        selected = _visual_enabled_sources()
        if source is None or (source != "no_action" and source not in selected):
            status.set("Choose one action source that is selected in Input sources, or choose No action.")
            return
        if visual_project.recorder.state == "paused":
            resumed = visual_project.resume(
                source_generation=visual_scope_generation,
                scope_current=True, focused=True,
            )
            if not resumed:
                stop_visual_teaching("Visual session could not resume; select and authorize the region again.")
                status.set("Visual teaching did not resume because its scope changed.")
                return
        else:
            try:
                visual_project.start(
                    scope_mode=visual_scope_mode,
                    source_generation=visual_scope_generation,
                    selected_inputs=selected,
                    scope_authorized=True,
                    explicit_teach_consent=True,
                    focused=True,
                )
            except (OSError, ValueError, RuntimeError, PermissionError) as error:
                stop_visual_teaching("Visual teaching could not start; select the region and consent again.")
                status.set("Visual teaching did not start. " + str(error))
                return
        continuous = visual_scope_mode == "selected_window"
        if not begin_visual_alignment(source):
            stop_visual_teaching("Visual action alignment could not start. Select and authorize the region again.")
            return
        if not continuous and not bind_visual_alignment_frame():
            stop_visual_teaching("The selected image could not be aligned. Select and authorize it again.")
            return
        if not _start_visual_controller(continuous=continuous):
            return
        if continuous and visual_controller_session is not None:
            poll_visual_controller(visual_alignment_context, visual_controller_session)
            if visual_project.recorder.state != "recording":
                return
        if continuous and not preview_running:
            start_monitoring()
            if not preview_running:
                stop_visual_teaching(
                    "Selected-window preview did not start; teaching was stopped and inputs were released."
                )
                status.set("Selected-window preview did not start; no teaching example was recorded.")
                return
        if visual_project.recorder.state != "recording":
            return
        status.set(
            "Visual teaching is recording only user-labeled examples from the selected region. "
            "Press Pause or Stop to release actions and end this session."
        )
        visual_project_status.set(
            f"Recording · {len(visual_project.examples)} reviewed example(s) retained; "
            "new rows are stored only after you choose a Record example button."
        )
        update_mouse_record_controls()

    def update_mouse_record_controls():
        context = visual_alignment_context
        record_ready = False
        try:
            record_ready = (
                visual_teach_consent.get() is True
                and visual_project.recorder.state == "recording"
                and context is not None
                and context["frame_id"] == visual_frame_id
                and frame is not None
                and visual_frame_captured_at_ms is not None
                and (visual_scope_mode != "one_shot_region"
                     or visual_region_frame_id == visual_frame_id)
                and visual_alignment_scope() is not None
            )
        except Exception:
            record_ready = False
        try:
            visual_record_button.configure(
                state="normal" if record_ready else "disabled",
            )
        except Exception:
            pass
        ready = False
        try:
            enabled_sources = _visual_enabled_sources()
            ready = (
                visual_teach_consent.get() is True
                and visual_project.recorder.state == "recording"
                and _visual_action_source_token() == "mouse"
                and "mouse" in enabled_sources
                and context is not None
                and context["source"] == "mouse"
                and context["frame_id"] == visual_frame_id
                and context.get("mouse_action_attempted_frame_id") != visual_frame_id
                and frame is not None
                and visual_frame_captured_at_ms is not None
                and (visual_scope_mode != "one_shot_region" or visual_region_frame_id == visual_frame_id)
                and visual_alignment_scope() is not None
            )
        except Exception:
            ready = False
        state = "normal" if ready else "disabled"
        for button in (visual_mouse_left_button, visual_mouse_stop_button, visual_mouse_right_button):
            try:
                button.configure(state=state)
            except Exception:
                pass

    def clear_mouse_record_evidence(context, expected_frame_id):
        if (context is None or context is not visual_alignment_context
                or context.get("source") != "mouse"
                or context.get("frame_id") != expected_frame_id
                or visual_frame_id != expected_frame_id):
            return
        try:
            context["project"].action_alignment.clear_input_evidence(context["ticket"])
        except (AttributeError, KeyError, PermissionError, RuntimeError, ValueError):
            clear_visual_alignment()
            update_mouse_record_controls()

    def capture_visual_example(*, mouse_action=None):
        mouse_context = visual_alignment_context
        mouse_frame_id = visual_frame_id
        if mouse_action is not None:
            if type(mouse_action) is not float or mouse_action not in (-1.0, 0.0, 1.0):
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                status.set("Choose Left, Stop 0, or Right to record a mouse example.")
                return
            if (mouse_context is None or mouse_context["source"] != "mouse"
                    or _visual_action_source_token() != "mouse"
                    or "mouse" not in _visual_enabled_sources()):
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                status.set("Select Mouse as the enabled action source before recording a mouse example.")
                return
        if mouse_action is None:
            if not visual_teach_consent.get() or not _visual_scope_or_clear(require_region=True):
                return
        else:
            current_scope = visual_alignment_scope()
            if (not visual_teach_consent.get() or current_scope is None
                    or visual_alignment_context is not mouse_context
                    or mouse_context is None or mouse_context.get("source") != "mouse"
                    or mouse_context.get("frame_id") != mouse_frame_id
                    or visual_frame_id != mouse_frame_id):
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                if (mouse_context is not None and visual_alignment_context is mouse_context
                        and mouse_context.get("frame_id") == mouse_frame_id
                        and visual_frame_id == mouse_frame_id):
                    status.set("The authorized mouse frame is no longer current. Wait for a valid frame.")
                return
        if visual_project.recorder.state != "recording":
            if mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
            status.set("Start visual teaching and explicitly consent before recording an example.")
            return
        if frame is None or visual_frame_captured_at_ms is None:
            if mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
            status.set("No current authorized frame is available; no example was recorded.")
            return
        if (visual_scope_mode == "one_shot_region"
                and visual_region_frame_id != visual_frame_id):
            if mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                if (mouse_context is not None and visual_alignment_context is mouse_context
                        and visual_frame_id == mouse_frame_id):
                    status.set("The selected one-shot image is no longer current. No mouse example was recorded.")
                return
            stop_visual_teaching("The one-shot image changed; select and authorize a new region.")
            status.set("The selected one-shot image is no longer current; no example was recorded.")
            return
        label = visual_label_text.get()
        if _contains_configured_secret(label, current_configured_secrets()):
            if mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
            status.set(
                "Visual teaching label rejected because it matches configured sensitive data; "
                "no example was recorded."
            )
            return
        existing_ids = {
            row.confirmed_label: row.label_id for row in visual_project.examples
        }
        label_id = existing_ids.get(label, max((row.label_id for row in visual_project.examples), default=0) + 1)
        try:
            validate_confirmed_label(label_id, label)
            context = visual_alignment_context
            current_frame = frame
            current_id = visual_frame_id
            current_scope = visual_alignment_scope()
            if (context is None or context["frame_id"] != current_id or current_scope is None
                    or (mouse_action is not None
                        and (context is not mouse_context or current_id != mouse_frame_id
                             or visual_frame_id != mouse_frame_id
                             or context["frame_id"] != mouse_frame_id))):
                if mouse_action is not None:
                    clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                if mouse_action is None or (
                        context is mouse_context and visual_alignment_context is mouse_context
                        and visual_frame_id == mouse_frame_id):
                    status.set("The displayed frame is no longer current. Wait for a new authorized frame.")
                return
            if (mouse_action is not None
                    and (context is not mouse_context
                         or context.get("mouse_action_attempted_frame_id") == current_id)):
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                if context is mouse_context and context is visual_alignment_context:
                    status.set("A mouse example was already attempted on this frame. Wait for a new frame.")
                return
            if (context["source"] == "controller" and visual_scope_mode == "selected_window"
                    and not refresh_visual_controller_sample(context, visual_controller_session)):
                if mouse_action is not None:
                    clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                status.set("The current controller input could not be verified. No example was recorded.")
                return
            if not stop_active_teach_supplement(
                    "A new visual teaching row is being recorded; the Signal Catch supplement was stopped first."):
                if mouse_action is not None:
                    clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                return
            scope = visual_alignment_scope()
            if (scope is None or context is not visual_alignment_context or frame is not current_frame
                    or visual_frame_id != current_id or label != visual_label_text.get()
                    or (mouse_action is not None
                        and (context is not mouse_context
                             or current_id != mouse_frame_id
                             or visual_frame_id != mouse_frame_id
                             or context["frame_id"] != mouse_frame_id
                             or context["source"] != "mouse"
                             or _visual_action_source_token() != "mouse"
                             or "mouse" not in _visual_enabled_sources()
                             or context.get("mouse_action_attempted_frame_id") == current_id))):
                if mouse_action is not None:
                    clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                if mouse_action is None or context is visual_alignment_context:
                    status.set("The visual selection changed. No example was recorded.")
                return
            capture_values = dict(
                action_ticket=context["ticket"], action_scope_token=context["token"],
                action_captured_at_ms=context["captured"], action_now_ms=scope["now_ms"],
                masks=tuple(vision_masks), label_id=label_id,
                confirmed_label=label, frame_timestamp_ms=visual_frame_captured_at_ms,
                frame_id=visual_frame_id, source_generation=visual_scope_generation,
                scope_current=True, focused=True, frame_ledger=visual_frame_ledger,
            )
            if mouse_action is not None:
                latest_scope = visual_alignment_scope()
                if (latest_scope is None or context is not mouse_context
                        or visual_alignment_context is not mouse_context
                        or context["source"] != "mouse"
                        or current_id != mouse_frame_id or visual_frame_id != mouse_frame_id
                        or context["frame_id"] != mouse_frame_id or frame is not current_frame):
                    clear_mouse_record_evidence(mouse_context, mouse_frame_id)
                    if (mouse_context is not None and visual_alignment_context is mouse_context
                            and mouse_context.get("frame_id") == mouse_frame_id
                            and visual_frame_id == mouse_frame_id):
                        status.set("The authorized mouse frame changed. No example was recorded.")
                    return
                capture_values["action_now_ms"] = latest_scope["now_ms"]
                capture_values["mouse_action"] = mouse_action
                context["mouse_action_attempted_frame_id"] = current_id
            row = visual_project.capture_aligned(current_frame, **capture_values)
            invalidate_teach_round_state(
                "Visual teaching data changed. Supplement plans and undo were invalidated."
            )
        except PermissionError as error:
            mouse_context_current = (
                mouse_context is not None
                and visual_alignment_context is mouse_context
                and mouse_context.get("source") == "mouse"
                and mouse_context.get("frame_id") == mouse_frame_id
                and visual_frame_id == mouse_frame_id
            )
            if mouse_action is None or mouse_context_current:
                stop_visual_teaching("The region or frame permission was invalidated; select it again.")
            elif mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
            if mouse_action is None or mouse_context_current:
                status.set("No visual example was recorded. " + str(error))
                if mouse_action is not None:
                    update_mouse_record_controls()
            return
        except (OSError, TypeError, ValueError, RuntimeError, MemoryError) as error:
            if mouse_action is not None:
                clear_mouse_record_evidence(mouse_context, mouse_frame_id)
            if mouse_action is None or (
                    mouse_context is not None
                    and visual_alignment_context is mouse_context
                    and mouse_context.get("frame_id") == mouse_frame_id
                    and visual_frame_id == mouse_frame_id):
                status.set("No visual example was recorded; the existing rows were kept. " + str(error))
                if mouse_action is not None:
                    update_mouse_record_controls()
            return
        render_visual_examples()
        if visual_scope_mode == "one_shot_region":
            stop_visual_teaching(
                "One visual example was recorded from this single authorized image. "
                "Select a new source generation for another image."
            )
            if mouse_action is not None:
                direction = {-1.0: "Left", 0.0: "Stop", 1.0: "Right"}[mouse_action]
                status.set(
                    f"One-shot mouse example recorded with {direction} action and stopped. "
                    "Select a new image to continue."
                )
            else:
                status.set(
                    "One-shot visual teaching recorded one row and stopped. Select a new image to continue."
                    if row.action is not None else
                    "The label was recorded without an action. Select a new image to continue."
                )
        else:
            visual_region_status.set(
                f"Selected region {row.normalized_region} · {len(visual_project.examples)} reviewed example(s)."
            )
            if mouse_action is not None:
                direction = {-1.0: "Left", 0.0: "Stop", 1.0: "Right"}[mouse_action]
                status.set(
                    f"One mouse example was recorded with {direction} action. No source image was saved."
                )
            else:
                status.set(
                    "One user-confirmed visual example was recorded. No source image was saved."
                    if row.action is not None else
                    "The label was recorded without an action because no current action could be verified."
                )
        update_mouse_record_controls()

    def predict_visual_example():
        nonlocal visual_prediction_token, visual_prediction, visual_prediction_binding
        if not _visual_scope_or_clear(require_region=True):
            return
        if frame is None:
            status.set("No retained authorized frame is available for visual prediction.")
            return
        clear_visual_prediction("Checking the current visual result.")
        token = object()
        visual_prediction_token = token
        project, current_frame, frame_id = visual_project, frame, visual_frame_id
        selection, generation = project.region_selection, visual_scope_generation
        masks = tuple(vision_masks)
        chosen, enabled = _visual_action_source_token(), _visual_enabled_sources()
        model = project.model
        source = chosen if chosen in enabled else None
        try:
            prediction = project.predict(
                current_frame, masks=masks, scope_current=True, focused=True, action_source=source,
            )
        except PermissionError as error:
            if visual_prediction_token is not token:
                return
            stop_visual_teaching("The selected region no longer matches this frame; select it again.")
            visual_prediction_text.set("Unknown — the region or mask changed; no label or action was suggested.")
            status.set("Visual prediction was rejected. " + str(error))
            return
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            if visual_prediction_token is token:
                clear_visual_prediction("Unknown — no supported visual result is available.")
                status.set("Visual prediction was not available. " + str(error))
            return
        if visual_prediction_token is not token:
            return
        if (project is not visual_project or current_frame is not frame or frame_id != visual_frame_id
                or selection is not visual_project.region_selection or generation != visual_scope_generation
                or masks != tuple(vision_masks) or chosen != _visual_action_source_token()
                or enabled != _visual_enabled_sources() or model is not visual_project.model
                or not _visual_scope_is_current()):
            clear_visual_prediction("The visual scope changed. Preview the authorized region again.")
            return
        if type(prediction) is VisualPrediction:
            visual_prediction = prediction
            visual_prediction_binding = (
                project, current_frame, frame_id, selection, generation, masks,
                chosen, enabled, model,
            )
        else:
            visual_prediction = None
            visual_prediction_binding = None
        detail = format_visual_prediction(prediction)
        if prediction is None:
            name = {"keyboard": "Keyboard", "mouse": "Mouse manual marking",
                    "controller": "Controller"}.get(source, "No action source")
            detail = f"{name} · 0 same-source examples. {detail} No input was sent."
        if chosen not in (None, "no_action") and source is None:
            detail = "The chosen action source is not enabled. " + detail
        visual_prediction_text.set(detail)
        status.set("Local visual result shown. It is a suggestion only. No input was sent.")
        update_one_direction_controls()
    def create_visual_project():
        nonlocal visual_project, visual_project_number
        clear("A new visual project was created. Select and authorize a region before use.")
        visual_project_number += 1
        name = f"Visual project {visual_project_number}"
        visual_project = VisualTeachingProject()
        visual_projects[name] = visual_project
        visual_project_var.set(name)
        visual_project_combo.configure(values=tuple(visual_projects))
        render_visual_examples()
        status.set("New in-memory visual project created. No view, input, or teaching permission was restored.")

    def _prepare_visual_import(examples):
        projects = []
        for _anchor, rows in group_visual_examples(tuple(examples)):
            project = VisualTeachingProject()
            project.replace_examples(rows)
            projects.append(project)
        return tuple(projects)

    def _prepare_visual_project_import(project_groups):
        groups = tuple(tuple(rows) for rows in project_groups)
        if (len(groups) < 2 or any(not rows for rows in groups)
                or sum(len(rows) for rows in groups) > 512):
            raise ValueError("The v7 visual project boundaries are invalid")
        projects = []
        for rows in groups:
            project = VisualTeachingProject()
            project.replace_examples(rows)
            projects.append(project)
        return tuple(projects)

    def _install_visual_import(projects):
        nonlocal visual_project, visual_project_number
        if not projects:
            return ()
        previous_number = visual_project_number
        previous_name = visual_project_var.get()
        previous_project = visual_project
        names = tuple(
            f"Visual project {previous_number + index}"
            for index in range(1, len(projects) + 1)
        )
        if any(name in visual_projects for name in names):
            raise RuntimeError("A visual project name is already in use")
        try:
            visual_project_combo.configure(values=tuple(visual_projects) + names)
            visual_projects.update(zip(names, projects))
            visual_project_number += len(projects)
            visual_project_var.set(names[0])
            visual_project = visual_projects[names[0]]
            visual_teach_consent.set(False)
            render_visual_examples()
            return names
        except Exception as error:
            try:
                _rollback_visual_import(
                    names, previous_name, previous_project, previous_number, projects,
                )
            except Exception as restore_error:
                raise ControllerPolicyRollbackError(
                    "The visual project could not be fully restored. Reopen the project."
                ) from restore_error
            raise error

    def _rollback_visual_import(names, previous_name, previous_project, previous_number, projects):
        nonlocal visual_project, visual_project_number
        owned = tuple(zip(names, projects))
        if (any(name in visual_projects and visual_projects[name] is not project
                for name, project in owned)
                or visual_project_var.get() not in (previous_name, *names)
                or not any(visual_project is project for project in (previous_project, *projects))
                or visual_project_number not in (previous_number, previous_number + len(projects))):
            raise RuntimeError("The visual project selection changed before restoration.")
        for name, _project in owned:
            visual_projects.pop(name, None)
        visual_project_number = previous_number
        visual_project = previous_project
        visual_project_var.set(previous_name)
        visual_project_combo.configure(values=tuple(visual_projects))
        render_visual_examples()

    def visual_project_changed(_event=None):
        clear_visual_evaluation()
        nonlocal visual_project
        selected = visual_project_var.get()
        if selected not in visual_projects:
            return
        if visual_projects[selected] is visual_project:
            return
        clear("Visual project changed. Re-select and authorize a region; no permission carries between projects.")
        visual_project = visual_projects[selected]
        render_visual_examples()
        status.set("Visual project changed. Select and authorize its region again before use.")

    def remove_visual_examples():
        selected = tuple(visual_review_tree.selection())
        if not selected:
            status.set("Select one or more visual examples to remove.")
            return
        try:
            ids = tuple(int(item) for item in selected)
            plan = visual_project.prepare_removal(ids)
        except (TypeError, ValueError, RuntimeError) as error:
            status.set("The selected rows could not be prepared for removal; examples were kept. " + str(error))
            return
        if not messagebox.askokcancel(
                "Remove reviewed visual examples",
                f"Remove {len(plan.removed_ids)} selected visual example(s) from this in-memory project? "
                "The remaining rows will be revalidated and the local model refitted only if supported. "
                "No ZIP or source image will be changed.",
                parent=root,
        ):
            status.set("Visual example removal cancelled; rows and model were kept.")
            return
        if not stop_active_teach_supplement(
                "Visual learning rows are changing; the active Teach supplement was stopped first."):
            return
        try:
            changed = visual_project.commit_removal(plan, confirmed=True)
        except (TypeError, ValueError, RuntimeError, MemoryError) as error:
            status.set("Visual examples were kept because the removal could not be revalidated. " + str(error))
            return
        if changed:
            invalidate_teach_round_state(
                "Visual teaching data changed. Supplement plans and undo were invalidated."
            )
            stop_visual_teaching("Visual examples were removed. Select and authorize the region again.")
            render_visual_examples()
            status.set("Selected visual examples were removed; remaining data was revalidated.")

    def prepare_learning_file_dialog(*, on_preview_paused=None):
        """Stop action teaching and pause capture before any local file chooser."""
        if comparison_busy:
            comparison_status_hint.set(
                "Wait for the local comparison to finish before opening another learning file."
            )
            return False
        if not stop_active_teach_supplement(
                "A learning-file operation stopped the active Teach supplement before file access."):
            return False
        invalidate_comparison_view()
        try:
            actions = learning_io_preflight_actions(
                visual_project.recorder.state,
                visual_teach_consent.get(),
                preview_running,
            )
            if "stop_visual_teaching" in actions:
                stop_visual_teaching(
                    "A learning-file operation stopped visual teaching. Select and authorize the region again."
                )
            if "pause_preview" in actions:
                was_running = preview_running
                pause_monitoring()
                if was_running and not preview_running and on_preview_paused is not None:
                    on_preview_paused()
        except Exception as error:
            status.set(
                "The learning-file operation was not opened because capture could not be safely paused. "
                + str(error)
            )
            return False
        return True

    @run_one_export_at_a_time
    def export_visual_project():
        if (active_page != "learning_data"
                or learning_tabs.select() != str(visual_data_content)):
            status.set("Open the visual teaching projects tab before exporting its reviewed examples.")
            return
        rows = tuple(visual_project.examples)
        if not rows:
            status.set("Record or load visual examples before exporting a visual bundle.")
            return
        watch = {"watch_visual_project": True}
        before_preflight = capture_export_context(**watch)
        if not prepare_learning_file_dialog():
            return
        if not export_context_is_current(watch, before_preflight):
            status.set("The selected visual project or workspace changed while capture was stopped; no file was exported.")
            return
        context = capture_export_context(**watch)
        try:
            if _contains_configured_secret(
                    [row.confirmed_label for row in rows], current_configured_secrets()):
                raise ValueError("A reviewed visual label matches configured sensitive data")
            plan = prepare_learning_bundle_preview(
                None, source_category="unknown", consent_scope="this_local_export_only",
                sample_sources=(), visual_examples=rows,
            )
            preview = format_visual_bundle_preview(
                plan, rows, configured_secrets=current_configured_secrets(),
            )
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
            status.set("Visual bundle preview failed; no file was written. Review the selected labels and try again.")
            return
        if not export_context_is_current(watch, context):
            status.set("The visual project changed during preview; no file was exported.")
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="Export reviewed visual examples",
            defaultextension=".zip", confirmoverwrite=False,
            filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
        )
        if not export_context_is_current(watch, context):
            status.set("The visual project or workspace changed after file selection; no file was exported.")
            return
        if not path:
            status.set("Visual bundle export cancelled; no file was written. Preview remains paused.")
            return
        if Path(path).exists():
            status.set("That visual bundle already exists. Existing files were preserved; choose a new name.")
            return
        confirmed = messagebox.askokcancel(
                "Confirm local visual bundle export",
                f"Destination: {Path(path).name}\n\n{preview}", parent=root,
        )
        if not export_context_is_current(watch, context):
            status.set("The visual project or workspace changed during confirmation; no file was written.")
            return
        if confirmed is not True:
            status.set("Visual bundle export declined; no file was written.")
            return
        if (_contains_configured_secret(
                    [row.confirmed_label for row in rows], current_configured_secrets())
                or Path(path).exists()
                or not isinstance(getattr(plan, "data", None), bytes)
                or len(plan.data) != plan.size_bytes
                or hashlib.sha256(plan.data).hexdigest() != plan.sha256):
            status.set("The confirmed visual snapshot, privacy check, or destination is no longer valid; no file was written.")
            return
        try:
            save_package_preview(plan, path)
        except FileExistsError:
            status.set("Export refused because the destination already exists; no file was overwritten.")
            return
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
            status.set("Visual bundle export failed; the source project was preserved.")
            return
        readback = verify_exported_bytes(path, plan.data)
        if readback == "mismatch":
            status.set("The visual bundle writer returned, but its output did not match the reviewed snapshot; the output was left untouched and recent projects were not updated.")
            return
        if readback == "unreadable":
            status.set("The visual bundle writer returned, but its output could not be read back; recent projects were not updated.")
            return
        if not export_context_is_current(watch, context):
            status.set("The confirmed visual bundle was written and byte-verified, but the active visual project changed during writing; recent projects were not updated.")
            return
        record_recent_project(path, 0)
        status.set(f"Exported the confirmed v6 visual bundle ({plan.size_bytes:,} bytes). Existing files were not overwritten.")

    def load_visual_project(selected_path=None, loaded_candidate=None, *, confirmed=False):
        if not prepare_learning_file_dialog():
            return False
        path = selected_path or filedialog.askopenfilename(
            parent=root, title="Load visual learning bundle",
            filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
        )
        if not path:
            status.set(
                "Visual bundle load cancelled; existing projects were kept. "
                "Teaching consent was revoked and preview remains paused."
            )
            return False
        try:
            candidate = loaded_candidate or load_local_learning_package(path)
            project_rows = visual_bundle_project_groups(candidate)
            if not project_rows:
                raise ValueError("This ZIP contains no visual teaching projects")
            is_v7 = (getattr(candidate, "review_base_version", None) == 7
                     or getattr(getattr(candidate, "provenance", None), "package_version", None) == 7)
            rows_count = sum(len(rows) for rows in project_rows)
            if is_v7:
                prepared = _prepare_visual_project_import(project_rows)
                preview_text = format_learning_candidate_preview(
                    candidate, path, imitation_strategy.get(),
                    configured_secrets=current_configured_secrets(),
                )
            else:
                rows = project_rows[0]
                if not rows:
                    raise ValueError("This ZIP contains no visual examples")
                if _contains_configured_secret(
                        [row.confirmed_label for row in rows], current_configured_secrets()):
                    raise ValueError(
                        "A loaded visual label matches a currently configured secret; the bundle was not displayed."
                    )
                prepared = _prepare_visual_import(rows)
                labels = sorted({row.confirmed_label for row in rows})
                preview_text = (
                    f"Import {len(rows)} validated visual example(s) into {len(prepared)} review project(s)?\n"
                    f"Labels: {', '.join(labels[:12])}{' …' if len(labels) > 12 else ''}\n"
                    "The visual rows are review data only. No PlayStyle or temporal model is activated by this action. "
                    "No capture, input or AI permission is restored."
                )
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            status.set(
                "Visual examples were rejected; existing projects were kept. "
                "Teaching consent was revoked and preview remains paused. " + str(error)
            )
            return False
        if not confirmed:
            accepted = (
                confirm_scrolled_preview(tk, ttk, root, "Review v7 visual projects", preview_text)
                if is_v7 else messagebox.askokcancel(
                    "Review visual learning bundle", preview_text, parent=root,
                )
            )
        else:
            accepted = True
        if not accepted:
            status.set(
                "Visual example import cancelled; existing projects and models were kept. "
                "Teaching consent was revoked before file access; preview remains paused."
            )
            return False
        if _contains_configured_secret(
                [row.confirmed_label for rows in project_rows for row in rows],
                current_configured_secrets()):
            status.set("Visual import stopped because a label matches configured sensitive data; no project was added.")
            return False
        try:
            if not clear(
                    "Visual data import confirmed. Select and authorize the region before any new capture."):
                raise RuntimeError("The visual review list could not be refreshed")
            names = _install_visual_import(prepared)
        except Exception as error:
            status.set(
                "Visual projects could not be installed; existing projects and models were kept. "
                + _safe_configured_text(str(error), current_configured_secrets())
            )
            return False
        invalidate_teach_round_state(
            "Visual learning projects were loaded. Pending supplement plans and undo were invalidated."
        )
        status.set(
            f"Imported {rows_count} reviewed visual example(s) into {len(names)} project(s). "
            "No capture, input, or AI permission was restored."
        )
        return True

    def _release_visual_inputs():
        nonlocal visual_controller_after, visual_controller_session, visual_keyboard_focus
        clear_visual_alignment()
        if visual_controller_after is not None:
            try:
                root.after_cancel(visual_controller_after)
            except tk.TclError:
                pass
            visual_controller_after = None
        if visual_controller_session is not None:
            visual_controller_session.stop()
            visual_controller_session = None
        visual_pressed_keys.clear()
        visual_keyboard_focus = False

    def stop_visual_teaching(message=None, *, clear_all_projects=False):
        nonlocal visual_region_frame_id, visual_region_generation, visual_region_mode, start
        projects = tuple(visual_projects.values()) if clear_all_projects else (visual_project,)
        for project in projects:
            project.clear_region_selection()
        _release_visual_inputs()
        visual_region_mode = False
        start = None
        canvas.delete("outline")
        visual_teach_consent.set(False)
        visual_region_frame_id = None
        visual_region_generation = None
        clear_visual_prediction("No visual prediction. Select and authorize a region again.")
        visual_region_status.set("No visual region selected.")
        update_mouse_record_controls()
        if message:
            visual_project_status.set(message)
        elif visual_project.examples:
            visual_project_status.set(
                f"{len(visual_project.examples)} reviewed example(s) retained; teaching is stopped and permission was cleared."
            )
        if not refresh_visual_review_safely(render_visual_examples):
            visual_project_status.set(
                "Visual teaching permission was cleared, but the review list could not be refreshed."
            )
            return False
        return True

    def pause_visual_teaching():
        if visual_project.recorder.state != "recording":
            status.set("Visual teaching is not recording.")
            return
        if not _visual_scope_is_current():
            stop_visual_teaching(
                "Visual scope became unavailable; teaching stopped and region permission was cleared."
            )
            status.set("Visual scope is no longer current. Select and authorize the region again.")
            return
        try:
            visual_project.pause(
                source_generation=visual_scope_generation,
                scope_current=True,
                focused=True,
            )
        except (OSError, ValueError, RuntimeError, PermissionError) as error:
            stop_visual_teaching("Visual teaching stopped because its scope could not be verified.")
            status.set("Visual teaching stopped; select and authorize the region again. " + str(error))
            return
        _release_visual_inputs()
        clear_visual_prediction("Visual teaching is paused. No input is pending.")
        update_mouse_record_controls()
        visual_project_status.set(
            f"Paused · {len(visual_project.examples)} reviewed example(s) retained; resume starts a new time segment."
        )
        status.set("Visual teaching paused. Active inputs were released; no source image was added.")

    def stop_visual_teaching_from_button():
        stop_visual_teaching("Visual teaching stopped. Select and authorize a region to start again.")
        status.set("Visual teaching stopped. Pending inputs and suggestions were cleared.")

    def monitor_frames(authorized_target, authorized_rect, authorized_masks,
                       scope_time_origin, token, stop_event):
        while not stop_event.is_set():
            try:
                if not foreground_scope_is_current(api, authorized_target):
                    raise PermissionError("Foreground or selected-window authorization changed")
                capture_stamps = []

                def mark_capture_complete():
                    captured_at = monotonic()
                    capture_stamps.append(make_preview_capture_stamp(
                        scope_time_origin, captured_at,
                        datetime.now().astimezone().isoformat(timespec="seconds"),
                    ))

                image = authorized_monitor_snapshot(
                    api, authorized_target, authorized_rect, authorized_masks,
                    on_captured=mark_capture_complete,
                )
                if stop_event.is_set():
                    image.close()
                    return
                if not foreground_scope_is_current(api, authorized_target):
                    image.close()
                    raise PermissionError("Foreground or selected-window authorization changed")
                if len(capture_stamps) != 1:
                    image.close()
                    raise RuntimeError("Capture time could not be verified")
                captured_at = capture_stamps[0]
                publish_preview((token, image, captured_at, None), stop_event)
            except PermissionError:
                stop_worker_for_scope_error(
                    token, stop_event,
                    "Foreground or selected-window authorization changed; preview was cleared.",
                )
                return
            except Exception as error:
                detail = str(error) if isinstance(error, (OSError, ValueError, MemoryError)) else type(error).__name__
                stop_worker_for_scope_error(token, stop_event, detail)
                return
            if stop_event.wait(0.25):
                return

    def poll_preview(expected_generation):
        nonlocal frame, photo, frame_timestamp
        nonlocal visual_frame_id, visual_frame_captured_at_ms, screen_review_plan
        nonlocal visual_frame_captured_at_monotonic
        if expected_generation != preview_generation:
            return
        if preview_running and not foreground_scope_is_current(api, target):
            clear("Foreground or selected-window authorization changed; preview and scope were cleared.")
            return
        while True:
            try:
                token, image, captured_at, error = preview_results.get_nowait()
            except Empty:
                break
            if token != preview_generation or not preview_running:
                if image is not None:
                    image.close()
                continue
            if not preview_delivery_is_current(api, target, token, preview_generation, preview_running):
                if image is not None:
                    image.close()
                clear("Foreground or selected-window authorization changed; preview and scope were cleared.")
                return
            if error:
                clear("Monitoring stopped; selected window is no longer available: " + error)
                break
            if not isinstance(captured_at, PreviewCaptureStamp):
                if image is not None:
                    image.close()
                clear("Capture time could not be verified; the old scope was cleared.")
                return
            previous = frame
            if discard_dimension_mismatch(
                    previous, image,
                    lambda: clear(
                    "Preview dimensions changed. The previous scope and masks were cleared; "
                    "select and authorize the source again."
                    ),
            ):
                return
            clear_frame_search(
                "A newer authorized frame arrived. The previous search result was cleared."
            )
            preserve_scene_history = (
                scene_category_history_opt_in.get() is True
                and scene_history_session[0] is not None
                and scene_history_ticket[0] is None
            )
            invalidate_analysis(preserve_scene_history=preserve_scene_history)
            frame = image
            frame_timestamp = captured_at.wall_time
            visual_frame_id += 1
            visual_frame_captured_at_ms = captured_at.elapsed_ms
            visual_frame_captured_at_monotonic = captured_at.captured_at_monotonic
            screen_review_plan = None
            screen_review_confirmed.set(False)
            screen_review_bounds_text.set(
                "A newer authorized frame arrived. Preview its exact pixel bounds before review."
            )
            for item_id in screen_review_result_tree.get_children(""):
                screen_review_result_tree.delete(item_id)
            if screen_review_snapshots:
                screen_review_status.set(
                    "A newer authorized frame is available. The prior visible result was cleared; "
                    "its metadata is retained only as a comparison baseline."
                )
            else:
                screen_review_status.set(
                    "A newer authorized frame is available. Preview its exact pixel bounds before review."
                )
            clear_visual_prediction("New authorized frame available. Preview a label or record one example.")
            if previous is not None:
                previous.close()
            show()
            if visual_alignment_context is not None and visual_project.recorder.state == "recording":
                bind_visual_alignment_frame()
            note_local_change_frame_arrived()
        update_monitor_buttons()
        if preview_running and expected_generation == preview_generation:
            preview_poll_loop.schedule(lambda: poll_preview(expected_generation))

    def start_monitoring():
        numeric_selection_epoch[0] += 1
        nonlocal preview_stop_event, preview_generation, preview_running, screen_review_plan
        nonlocal bar_measurement_generation
        if (one_direction_action_panel is not None
                and one_direction_action_panel.state().pending):
            status.set("Confirm or cancel the current direction before starting preview.")
            return
        if target is None or frame is None:
            status.set("Select and allow one window before starting preview.")
            return
        if preview_running:
            return
        clear_frame_search("Preview is starting. Search the next paused frame after it stops.")
        clear_location_preview()
        cancel_bar_measurement_gesture()
        bar_measurement_generation += 1
        bar_measurement_state.clear_current_values()
        bar_roles_confirmed.set(False)
        bar_sample_text.set(
            "Starting preview. Any unconfirmed sample and previous estimate were cleared; confirmed colors remain tied to this scope."
        )
        bar_measurement_status.set(
            "No current measurement. Preview is starting; a new reading requires a later authorized frame and an explicit Measure action."
        )
        if not foreground_scope_is_current(api, target):
            clear("Foreground or selected-window authorization could not be verified; scope was cleared and preview did not start.")
            return
        authorized_target, authorized_rect = target, source_rect
        authorized_masks = tuple(vision_masks)
        scope_time_origin = visual_scope_time_origin
        if (type(scope_time_origin) not in (int, float)
                or not isfinite(scope_time_origin) or scope_time_origin < 0):
            clear("The authorized capture time is unavailable; select the window again.")
            return
        screen_review_plan = None
        screen_review_confirmed.set(False)
        screen_review_bounds_text.set(
            "Preview a later captured frame before reviewing exact pixel bounds."
        )
        for item_id in screen_review_result_tree.get_children(""):
            screen_review_result_tree.delete(item_id)
        screen_review_status.set(
            "Preview is starting. Previous visible results were cleared. "
            "A prior explicit review is retained only as a comparison baseline."
            if screen_review_snapshots else
            "Preview is starting. Review will use a later explicitly captured frame."
        )
        with preview_lock:
            preview_generation += 1
            token = preview_generation
            preview_stop_event = Event()
            preview_running = True
        try:
            Thread(target=monitor_frames,
                   args=(authorized_target, authorized_rect, authorized_masks,
                         scope_time_origin, token, preview_stop_event),
                   daemon=True).start()
        except RuntimeError:
            preview_running = False
            preview_stop_event = None
            status.set("Preview thread could not start. No capture is running.")
            bar_measurement_status.set(
                "Preview did not start. The previous measurement was cleared; no current-frame reading is available."
            )
            update_monitor_buttons()
            return
        status.set("Selected-window preview is live at up to four snapshots per second.")
        update_monitor_buttons()
        preview_poll_loop.schedule(lambda: poll_preview(token))

    def pause_monitoring():
        if not preview_running:
            status.set("Preview is already paused or stopped.")
            return
        if (visual_scope_mode == "selected_window"
                and visual_project.recorder.state == "recording"):
            pause_visual_teaching()
        stop_monitoring(paused=True)
        status.set("Preview paused. The selected-window authorization remains active until Stop or focus loss.")
        sync_bar_measurement_frame()
        update_bar_measurement_controls()

    def handle_focus_loss(_event=None):
        if practice_run is not None and practice_run.is_active:
            stop_active_practice("focus")
        if one_direction_focus_handoff[0]:
            return
        if active_page not in ("monitor", "ai_assist") or (not preview_running and frame is None):
            return
        if not _current_visual_source_is_current(target, source_label):
            clear("ShadowPlayer lost foreground focus or the selected window changed; scope was cleared.")

    def cancel_pending_region_selection():
        nonlocal region_selection_token, region_selection_cancel
        nonlocal visual_scope_display_geometry
        cancel_selection = region_selection_cancel
        region_selection_token = None
        region_selection_cancel = None
        if cancel_selection is not None:
            try:
                cancel_selection()
            except Exception:
                pass

    def close_region_delivery_image(image):
        close_region_delivery_image_once(region_delivery_images, image)

    def clear(message="Preview cleared", *, _from_direction_panel=False):
        clear_scene_history()
        if not _from_direction_panel and one_direction_action_panel is not None:
            one_direction_clear_message[0] = message
            one_direction_clear_result[0] = None
            try:
                one_direction_action_panel.invalidate()
            except Exception:
                pass
            finally:
                one_direction_clear_message[0] = None
            if one_direction_clear_result[0] is not None:
                return one_direction_clear_result[0]
        numeric_selection_epoch[0] += 1
        nonlocal target, frame, photo, start, source_label, source_rect, source_size, crop_mode, mask_mode, frame_timestamp
        nonlocal visual_scope_generation, visual_scope_mode, visual_region_mode
        nonlocal visual_scope_display_geometry, narrow_gesture_snapshot, fixed_crop_snapshot
        nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
        nonlocal visual_frame_captured_at_monotonic, visual_keyboard_focus
        stop_active_practice("page", close_window=True)
        clear_bar_measurement(
            "Selected source authorization was cleared. Bar colors and results were discarded.",
            require_new_frame=True,
        )
        invalidate_local_change_comparison(
            "The selected source or authorization was cleared. Local comparison data was discarded."
        )
        cancel_pending_region_selection()
        invalidate_screen_review(
            "The source or page changed. Select current visual projects and review bounds again.",
            clear_selection=True,
        )
        visual_cleanup_ok = stop_visual_teaching(clear_all_projects=True)
        stop_monitoring()
        canvas.delete("all")
        if frame is not None:
            delivery_entry = region_delivery_images.get(id(frame))
            if delivery_entry is not None and delivery_entry[0] is frame:
                close_region_delivery_image(frame)
            else:
                frame.close()
        clear_reading_baseline()
        vision_masks.clear()
        target = frame = photo = start = None
        source_label = source_rect = source_size = None
        visual_scope_display_geometry = None
        primary_display_dpi_window[0] = None
        narrow_gesture_snapshot = None
        fixed_crop_snapshot = None
        frame_timestamp = None
        crop_mode = False
        mask_mode = False
        visual_scope_generation += 1
        visual_scope_mode = None
        visual_region_mode = False
        visual_scope_time_origin = None
        visual_frame_captured_at_ms = None
        visual_frame_captured_at_monotonic = None
        visual_keyboard_focus = False
        one_direction_focus_handoff[0] = False
        invalidate_analysis()
        status.set(message)
        update_monitor_buttons()
        return visual_cleanup_ok

    def refresh():
        clear("Choose a window to begin.")
        picker.set("")
        items.clear()
        if ui_test_screen2:
            picker.configure(values=())
            allow_target_button.configure(state="disabled")
            status.set("Screen 2 UI test mode: external windows and display capture are disabled.")
            return
        try:
            items.extend(api.targets())
        except OSError as error:
            status.set(str(error))
        picker["values"] = [f"{t.title}  •  PID {t.pid}  •  {t.handle:#x}" for t in items]
        allow_target_button.configure(state="normal" if items else "disabled")

    def stop_active_practice(reason="stop", *, close_window=False):
        nonlocal practice_poll_after, practice_poll_ticket
        context = practice_context
        run = practice_run
        if practice_poll_after is not None:
            try:
                root.after_cancel(practice_poll_after)
            except Exception:
                pass
            practice_poll_after = None
        if context is not None and practice_poll_ticket is context.get("poll_ticket"):
            practice_poll_ticket = None
            context["poll_ticket"] = None
            context["poll_timer_id"] = None
        if run is not None and run.is_active:
            run.stop(reason)
        window = practice_window
        if window is not None and window._phase not in ("complete", "closed"):
            window.set_stopped("Practice stopped and its one-round permission was revoked.")
        if close_window and window is not None:
            window.close()
        if context is not None and context is practice_context:
            context["scope_invalidated"] = True

    def schedule_practice_poll(context):
        nonlocal practice_poll_after, practice_poll_ticket
        run = context.get("run")
        window = context.get("window")
        round_id = context.get("round_id")
        if (context is not practice_context or run is None
                or practice_window is not window
                or run is not practice_run
                or type(round_id) is not int
                or context.get("scope_invalidated") is True):
            return
        if not run.is_active and not run.has_pending_operation:
            return
        if practice_poll_ticket is not None:
            return

        timer = {"id": None}
        ticket = object()
        practice_poll_ticket = ticket
        context["poll_ticket"] = ticket
        context["poll_timer_id"] = None

        def poll():
            nonlocal practice_poll_after, practice_poll_ticket
            timer_id = timer["id"]
            if not _practice_poll_ticket_is_current(
                    context, run, window, round_id, timer_id,
                    current_context=practice_context,
                    current_run=practice_run,
                    current_window=practice_window,
                    current_round_id=context.get("round_id"),
                    current_timer_id=practice_poll_after,
                    ticket=ticket, current_ticket=practice_poll_ticket):
                return
            practice_poll_after = None
            practice_poll_ticket = None
            context["poll_ticket"] = None
            context["poll_timer_id"] = None
            if (not _practice_poll_owner_is_current(
                    context, run, window, round_id,
                    current_context=practice_context,
                    current_run=practice_run,
                    current_window=practice_window,
                    current_round_id=context.get("round_id"))
                    or context.get("scope_invalidated") is True):
                return
            try:
                run.poll()
                if (not _practice_poll_owner_is_current(
                        context, run, window, round_id,
                        current_context=practice_context,
                        current_run=practice_run,
                        current_window=practice_window,
                        current_round_id=context.get("round_id"))
                        or context.get("scope_invalidated") is True):
                    return
                if run.needs_frame:
                    run.request_frame()
            except Exception:
                if (not _practice_poll_owner_is_current(
                        context, run, window, round_id,
                        current_context=practice_context,
                        current_run=practice_run,
                        current_window=practice_window,
                        current_round_id=context.get("round_id"))):
                    return
                run.stop("unavailable")
                window.set_stopped(
                    "Practice stopped after an internal check failed. No action was retried."
                )
            if (context is practice_context and practice_run is run
                    and practice_window is window
                    and context.get("round_id") == round_id):
                schedule_practice_poll(context)

        try:
            timer_id = root.after(25, poll)
            if (practice_poll_ticket is ticket
                    and _practice_poll_owner_is_current(
                        context, run, window, round_id,
                        current_context=practice_context,
                        current_run=practice_run,
                        current_window=practice_window,
                        current_round_id=context.get("round_id"))):
                timer["id"] = timer_id
                practice_poll_after = timer_id
                context["poll_timer_id"] = timer_id
            else:
                try:
                    root.after_cancel(timer_id)
                except Exception:
                    pass
        except Exception:
            if (practice_poll_ticket is ticket
                    and _practice_poll_owner_is_current(
                        context, run, window, round_id,
                        current_context=practice_context,
                        current_run=practice_run,
                        current_window=practice_window,
                        current_round_id=context.get("round_id"))):
                practice_poll_ticket = None
                context["poll_ticket"] = None
                context["poll_timer_id"] = None
                run.stop("unavailable")
                window.set_stopped(
                    "Practice polling could not continue. Its permission was revoked."
                )

    def open_first_party_practice():
        nonlocal practice_window, practice_run, practice_context
        nonlocal practice_generation, practice_round_serial, practice_focus_active
        if ui_test_screen2:
            status.set("First-party Practice is unavailable in this UI test mode.")
            return False
        if active_page != "monitor":
            status.set("Open Game Monitor before opening first-party Practice.")
            return False
        if (target is not None or frame is not None or source_label is not None
                or preview_running or region_selection_token is not None):
            status.set(
                "Stop and clear the current Monitor source and finish any one-shot selection before opening Practice."
            )
            return False
        if practice_window is not None:
            try:
                if practice_window.window.winfo_exists():
                    practice_window.window.lift()
                    return False
            except Exception:
                pass
            practice_window = None
        try:
            from shadowplayer_worker.practice import practice_host as practice_host_module
            from shadowplayer_worker.practice import practice_session as practice_session_module
            from shadowplayer_worker.app.practice_ui import (
                PracticeRun, PracticeWindow,
                validate_keyboard_practice_data,
            )
            try:
                from shadowplayer_worker.practice.practice_keyboard import KeyboardPracticePolicy
            except ImportError:
                KeyboardPracticePolicy = None
            model_digest = _practice_model_digest(model)
            model_runtime_snapshot = _practice_model_runtime_snapshot(model)
        except Exception:
            status.set("First-party Practice could not load its fixed local modules. No target was opened.")
            return False

        practice_generation += 1
        generation = practice_generation
        strategy_snapshot = practice_strategy_value[0]
        window_holder = {"window": None}
        context = {
            "generation": generation,
            "visual_scope_generation": visual_scope_generation,
            "window": None,
            "run": None,
            "strategy": strategy_snapshot,
            "model": model,
            "model_digest": model_digest,
            "model_runtime_snapshot": model_runtime_snapshot,
            "revision": teach_round_revision,
            "round_id": None,
            "baseline": None,
            "mode": None,
            "group": None,
            "index": None,
            "source": None,
            "authorized": False,
            "scope_invalidated": False,
        }
        practice_context = context
        practice_focus_active = False

        def current_keyboard_snapshot():
            if strategy_snapshot != "PlayStyle":
                return (
                    False,
                    "Select PlayStyle manually before choosing the experimental keyboard policy.",
                    (), (), None,
                )
            return validate_keyboard_practice_data(
                model, tuple(review_examples), ai_reviews.records,
                active_teach=(teach_round_active is True or teach_round_busy is True),
                pending_teach=(pending_teach_outcome is not None
                               or pending_teach_plan is not None
                               or pending_teach_stale is True),
                ai_pending=(ai_worker_busy is True or ai_review_busy is True
                            or ai_active_mailbox is not None
                            or (ai_inspection is not None and ai_reviewed is not True)
                            or (ai_result_request_token is not None and ai_reviewed is not True)),
            )

        keyboard_snapshot = current_keyboard_snapshot()
        keyboard_available = (
            KeyboardPracticePolicy is not None
            and callable(getattr(KeyboardPracticePolicy, "fit", None))
            and keyboard_snapshot[0] is True
        )
        keyboard_reason = (
            keyboard_snapshot[1] if keyboard_snapshot[0] is not True
            else "The experimental keyboard classifier is not available in this build."
        )

        def practice_model_is_current():
            return (
                model is context["model"]
                and teach_round_revision == context["revision"]
                and _practice_model_runtime_is_current(
                    model, context["model_runtime_snapshot"],
                )
            )

        def keyboard_runtime_binding_is_current():
            try:
                bound_examples = context.get("keyboard_examples_ref")
                bound_ledger = context.get("keyboard_ledger_ref")
                if (context.get("keyboard_binding") is None
                        or bound_examples is None or review_examples is not bound_examples
                        or bound_ledger is None or ai_reviews is not bound_ledger
                        or tuple(ai_reviews.records) != context.get("keyboard_ledger_records")
                        or not practice_model_is_current()
                        or teach_round_active is True or teach_round_busy is True
                        or pending_teach_outcome is not None
                        or pending_teach_plan is not None or pending_teach_stale is True
                        or ai_worker_busy is True or ai_review_busy is True
                        or ai_active_mailbox is not None
                        or (ai_inspection is not None and ai_reviewed is not True)
                        or (ai_result_request_token is not None and ai_reviewed is not True)):
                    return False
                return True
            except Exception:
                return False

        def validate_practice_target(host, candidate):
            try:
                return (
                    type(candidate) is Target
                    and type(host.pid) is int and host.pid > 0
                    and type(host.hwnd) is int and host.hwnd > 0
                    and candidate.handle == host.hwnd
                    and candidate.pid == host.pid
                    and candidate.thread > 0
                    and candidate.title == practice_host_module.PRACTICE_WINDOW_TITLE
                    and candidate.kind == practice_host_module.PRACTICE_WINDOW_CLASS
                    and candidate.size == practice_host_module.PRACTICE_CLIENT_SIZE
                    and candidate.geometry is not None
                )
            except Exception:
                return False

        def practice_scope_is_current(request_generation, host, candidate):
            if (context is not practice_context
                    or request_generation != generation
                    or practice_generation != generation
                    or practice_window is not window_holder["window"]
                    or practice_run is not context.get("run")
                    or active_page != "monitor"
                    or visual_scope_generation != context["visual_scope_generation"]
                    or target is not None or frame is not None or source_label is not None
                    or preview_running or region_selection_token is not None
                    or context.get("scope_invalidated") is True
                    or practice_strategy_value[0] != strategy_snapshot
                    or model is not context["model"]
                    or teach_round_revision != context["revision"]
                    or not validate_practice_target(host, candidate)
                    or not foreground_application_is_current(api)):
                return False
            run = context.get("run")
            if run is not None and run.authorized and not practice_focus_active:
                return False
            if context.get("mode") == "imitate":
                if (strategy_snapshot != "PlayStyle" or model.ready is not True
                        or not practice_model_is_current()):
                    return False
            if context.get("policy_kind") == "play_style":
                if (context.get("policy") is not model
                        or not practice_model_is_current()
                        or context.get("policy_digest") != context.get("model_digest")):
                    return False
            if context.get("policy_kind") == "keyboard_tree":
                policy = context.get("policy")
                if (not keyboard_runtime_binding_is_current()
                        or getattr(policy, "ready", False) is not True
                        or getattr(policy, "sha256", None) != context.get("policy_digest")):
                    return False
            if context.get("mode") == "teach" and context.get("authorized"):
                if (not teach_round_active
                        or teach_round_active_id != context["round_id"]
                        or teach_round_base_revision != context["revision"]):
                    return False
            try:
                current = api.identify(candidate.handle)
                return target_identity_matches(api, candidate, current)
            except Exception:
                return False

        def on_launch(mode, group, index, source):
            nonlocal practice_run, practice_round_serial
            window = window_holder["window"]
            if (context is not practice_context or active_page != "monitor"
                    or practice_window is not window
                    or visual_scope_generation != context["visual_scope_generation"]
                    or target is not None or frame is not None or source_label is not None
                    or preview_running or region_selection_token is not None
                    or practice_strategy_value[0] != strategy_snapshot
                    or teach_round_revision != context["revision"]
                    or practice_run is not None):
                return False
            if (mode == "teach" and (
                    teach_round_active or pending_teach_outcome is not None
                    or teach_round_busy or model.sample_count >= PlayStyle.CAPACITY)):
                return False
            selected_policy = getattr(window, "selected_policy", "play_style")
            policy = None
            policy_kind = "none"
            policy_name = "No prepared strategy"
            policy_digest = None
            policy_samples = 0
            keyboard_binding = None
            keyboard_rows = ()
            keyboard_sources = ()
            if mode == "teach":
                policy_name = "Manual Teach"
            elif selected_policy == "keyboard_tree":
                if (mode not in ("preview", "imitate")
                        or group == "evaluation"
                        or strategy_snapshot != "PlayStyle"
                        or KeyboardPracticePolicy is None):
                    if window is not None:
                        window.set_launch_error(
                            "The experimental keyboard policy is unavailable for this mode, strategy, or reserved evaluation start."
                        )
                    return False
                eligibility = current_keyboard_snapshot()
                if eligibility[0] is not True:
                    window.set_launch_error(
                        "The experimental keyboard policy is no longer eligible: " + eligibility[1]
                    )
                    return False
                try:
                    candidate_policy = KeyboardPracticePolicy.fit(
                        eligibility[2], sample_sources=eligibility[3],
                    )
                    candidate_digest = candidate_policy.sha256
                    if (getattr(candidate_policy, "ready", False) is not True
                            or type(candidate_digest) is not str
                            or len(candidate_digest) != 64
                            or any(ch not in "0123456789abcdef" for ch in candidate_digest)
                            or getattr(candidate_policy, "sample_count", None) != len(eligibility[2])):
                        raise ValueError("The experimental policy fingerprint did not match its source rows")
                except Exception:
                    window.set_launch_error(
                        "The experimental keyboard policy could not be built from the verified frozen rows. No fallback was selected."
                    )
                    return False
                policy = candidate_policy
                policy_kind = "keyboard_tree"
                policy_name = "Keyboard decision tree (experimental)"
                policy_digest = candidate_digest
                policy_samples = candidate_policy.sample_count
                keyboard_binding = eligibility[4]
                keyboard_rows = eligibility[2]
                keyboard_sources = eligibility[3]
            elif selected_policy == "play_style":
                if strategy_snapshot != "PlayStyle":
                    window.set_launch_error(
                        "PlayStyle is not the selected strategy. Change the app strategy manually; no fallback is used."
                    )
                    return False
                if mode == "imitate" and (
                        model.ready is not True
                        or not practice_model_is_current()):
                    window.set_launch_error("The selected PlayStyle is not ready or its fingerprint changed.")
                    return False
                if model.ready is True or mode == "preview":
                    policy = model
                    policy_kind = "play_style"
                    policy_name = (
                        "PlayStyle" if model.ready is True
                        else "PlayStyle not trained"
                    )
                    policy_digest = context["model_digest"]
                    policy_samples = model.sample_count
                elif mode == "preview":
                    policy_name = "PlayStyle not trained"
                else:
                    policy_name = "No trained PlayStyle strategy"
            elif selected_policy == "none" and mode == "preview":
                if strategy_snapshot == "Temporal":
                    policy_name = "Temporal selected; no compatible Practice policy"
                else:
                    policy_name = "No prepared strategy"
            else:
                if window is not None:
                    window.set_launch_error(
                        "Imitation requires an explicitly selected, eligible policy. No fallback was selected."
                    )
                return False
            if practice_round_serial >= MAX_TEACH_ROUND_REVISION:
                return False
            practice_round_serial += 1
            round_id = practice_round_serial
            context.update({
                "round_id": round_id,
                "mode": mode,
                "group": group,
                "index": index,
                "source": source,
                "revision": teach_round_revision,
                "model": model,
                "model_digest": model_digest,
                "policy_kind": policy_kind,
                "policy_name": policy_name,
                "policy": policy,
                "policy_digest": policy_digest,
                "policy_samples": policy_samples,
                "keyboard_binding": keyboard_binding,
                "keyboard_rows": keyboard_rows,
                "keyboard_sources": keyboard_sources,
                "keyboard_examples_ref": (
                    review_examples if selected_policy == "keyboard_tree" else None
                ),
                "keyboard_ledger_ref": (
                    ai_reviews if selected_policy == "keyboard_tree" else None
                ),
                "keyboard_ledger_records": (
                    tuple(ai_reviews.records) if selected_policy == "keyboard_tree" else None
                ),
            })
            if window is not None:
                window.set_policy_identity(
                    policy_name, policy_digest, policy_samples,
                )
            run = PracticeRun(
                practice_session_module,
                host_launcher=lambda session, selected_group, selected_index: (
                    practice_host_module.PracticeHost.launch(
                        session, selected_group, selected_index,
                    )
                ),
                identify_target=lambda host: api.identify(host.hwnd),
                validate_target=validate_practice_target,
                capture_frame=lambda selected_target: api.render(
                    selected_target.handle, selected_target.size,
                ),
                scope_is_current=practice_scope_is_current,
                on_ready=lambda selected_target: window_holder["window"].target_ready(selected_target),
                on_frame=lambda image, observation, state: (
                    window_holder["window"].show_frame(image, observation, state)
                ),
                on_status=lambda text: on_status(text),
                on_complete=lambda state: on_complete(state),
                clock=monotonic,
            )
            context["run"] = run
            practice_run = run
            started = run.launch(
                mode=mode, group=group, index=index, source=source,
                generation=generation, round_id=round_id,
                base_revision=context["revision"], policy=policy,
            )
            if started is not True:
                practice_run = None
                context["run"] = None
                return False
            playstyle_strategy_button.configure(state="disabled")
            temporal_strategy_button.configure(state="disabled")
            schedule_practice_poll(context)
            return True

        def on_authorize():
            nonlocal teach_round_active, teach_round_active_id
            nonlocal teach_round_base_revision, teach_round_comparison_baseline
            run = context.get("run")
            if (run is None or context is not practice_context
                    or active_page != "monitor"
                    or practice_strategy_value[0] != strategy_snapshot
                    or teach_round_revision != context["revision"]
                    or practice_focus_active is not True):
                return False
            if context["mode"] == "teach":
                if (teach_round_active or pending_teach_outcome is not None
                        or teach_round_busy or model.sample_count >= PlayStyle.CAPACITY):
                    return False
                try:
                    baseline = make_teach_round_comparison_baseline()
                except Exception:
                    return False
                if baseline.get("revision") != context["revision"]:
                    return False
                context["baseline"] = baseline
                teach_round_comparison_baseline = baseline
                teach_round_active = True
                teach_round_active_id = context["round_id"]
                teach_round_base_revision = context["revision"]
                update_teach_supplement_controls()
            authorized = run.authorize_first_frame() is True
            if authorized:
                context["authorized"] = True
                schedule_practice_poll(context)
                return True
            if context["mode"] == "teach" and teach_round_active_id == context["round_id"]:
                teach_round_active = False
                teach_round_active_id = None
                teach_round_base_revision = None
                if teach_round_comparison_baseline is context["baseline"]:
                    teach_round_comparison_baseline = None
                context["baseline"] = None
                update_teach_supplement_controls()
            return False

        def on_stop(reason):
            run = context.get("run")
            if run is None:
                context["scope_invalidated"] = True
                return False
            context["scope_invalidated"] = True
            return run.stop(reason)

        def on_focus_changed(active):
            nonlocal practice_focus_active
            if context is practice_context:
                practice_focus_active = active is True

        def release_practice_teach_reservation(owner, round_id, *, status_text=None):
            nonlocal teach_round_active, teach_round_active_id
            nonlocal teach_round_base_revision, teach_round_comparison_baseline
            if (owner is not practice_context
                    or owner.get("generation") != practice_generation
                    or owner.get("mode") != "teach"
                    or type(round_id) is not int
                    or owner.get("round_id") != round_id
                    or teach_round_active_id != round_id
                    or teach_round_active is not True):
                return False
            teach_round_active = False
            teach_round_active_id = None
            teach_round_base_revision = None
            if teach_round_comparison_baseline is owner.get("baseline"):
                teach_round_comparison_baseline = None
            update_teach_supplement_controls()
            if type(status_text) is str:
                run_teach_round_ui_update(lambda: teach_round_status.set(status_text))
            return True

        def on_status(text):
            window = window_holder["window"]
            if context is not practice_context or window is None:
                return
            run = context.get("run")
            if (text == "Practice ended, but its result could not be handed to review. No data was added automatically."
                    and context.get("mode") == "teach"):
                release_practice_teach_reservation(
                    context, context.get("round_id"),
                    status_text="The Practice result could not be handed to Teach review. The reservation was released; no rows were added.",
                )
            if run is not None and run.phase in ("stopped", "complete"):
                window.set_stopped(text)
            else:
                window.set_status(text)

        def on_complete(state):
            window = window_holder["window"]
            run = context.get("run")
            outcome = getattr(state, "outcome", None)
            current = (
                context is practice_context
                and context.get("generation") == generation
                and practice_generation == generation
                and context.get("window") is window
                and window is practice_window
                and context.get("run") is run
                and run is practice_run
                and run is not None
                and run.state is state
                and active_page == "monitor"
                and visual_scope_generation == context["visual_scope_generation"]
                and target is None and frame is None and source_label is None
                and not preview_running and region_selection_token is None
                and teach_round_revision == context["revision"]
                and model is context["model"]
            )
            handed_off = False
            failure = None
            try:
                if current and context.get("mode") == "teach" and outcome is not None:
                    result = getattr(state, "result", None)
                    outcome_matches = (
                        getattr(outcome, "round_id", None) == context.get("round_id")
                        and getattr(outcome, "base_revision", None) == context["revision"]
                        and outcome is getattr(state, "outcome", None)
                        and teach_round_active is True
                        and teach_round_active_id == context.get("round_id")
                        and teach_round_base_revision == context["revision"]
                    )
                    miss_authorized = (
                        context.get("authorized") is True
                        and context.get("scope_invalidated") is not True
                    )
                    miss_scope_current = False
                    if current and outcome_matches and miss_authorized:
                        miss_scope_current = practice_scope_is_current(
                            generation, run.host, run.target,
                        ) is True
                    handoff_kind = _practice_teach_handoff_kind(
                        outcome, result, phase=run.phase,
                        steps=getattr(state, "steps", None),
                        context_current=current,
                        outcome_matches=outcome_matches,
                        authorized=miss_authorized,
                        scope_current=miss_scope_current,
                    )
                    if getattr(outcome, "completed", None) is True:
                        if handoff_kind == "complete":
                            handed_off = receive_teach_supplement(
                                outcome, practice_handoff=True,
                            ) is True
                        else:
                            failure = (
                                "The completed Practice round no longer matches its authorized Monitor scope. "
                                "No Teach rows were handed off."
                            )
                    elif (getattr(outcome, "completed", None) is False
                            and run.phase == "complete"
                            and getattr(result, "reason", None) == "miss"):
                        if handoff_kind == "miss":
                            handed_off = receive_teach_supplement(
                                outcome, practice_handoff=True, practice_miss=True,
                            ) is True
                        else:
                            failure = (
                                "The missed Practice round no longer matches its authorized Monitor scope. "
                                "No Teach rows were handed off."
                            )
                    elif (outcome_matches and run.phase == "stopped"
                            and getattr(result, "success", None) is False):
                        handed_off = receive_teach_supplement(outcome) is True
                    else:
                        failure = "The Practice result did not match the current Teach round. No rows were handed off."
                elif (context is practice_context
                        and context.get("mode") == "teach"
                        and teach_round_active_id == context.get("round_id")):
                    failure = "The Practice callback became stale. Its Teach reservation was released; no rows were added."
            except Exception:
                failure = "The Practice result could not be verified for Teach review. No rows were added."
            finally:
                if context.get("mode") == "teach" and not handed_off:
                    release_practice_teach_reservation(
                        context, context.get("round_id"), status_text=failure,
                    )
                if current and window is not None:
                    try:
                        window.show_result(state)
                        if failure is not None:
                            window.set_status(failure)
                    except Exception:
                        if context.get("mode") == "teach":
                            release_practice_teach_reservation(
                                context, context.get("round_id"),
                            )

        def on_close(closed_window):
            nonlocal practice_window, practice_run, practice_context
            nonlocal practice_generation, practice_poll_after, practice_poll_ticket
            nonlocal practice_focus_active
            if not _practice_close_callback_is_current(
                    context, closed_window,
                    current_context=practice_context,
                    current_window=practice_window):
                return False
            closing_run = context.get("run")
            closing_round_id = context.get("round_id")
            closing_ticket = context.get("poll_ticket")
            closing_timer_id = context.get("poll_timer_id")
            release_practice_teach_reservation(
                context, context.get("round_id"),
                status_text=(
                    "Practice closed before the Teach result was handed off. The reservation was released; no rows were added."
                ),
            )
            if (not _practice_close_callback_is_current(
                    context, closed_window,
                    current_context=practice_context,
                    current_window=practice_window)
                    or context.get("run") is not closing_run
                    or context.get("round_id") != closing_round_id):
                return False
            if (practice_poll_ticket is closing_ticket
                    and closing_ticket is not None
                    and practice_poll_after == closing_timer_id):
                try:
                    if closing_timer_id is not None:
                        root.after_cancel(closing_timer_id)
                except Exception:
                    pass
                if (practice_poll_ticket is closing_ticket
                        and practice_poll_after == closing_timer_id
                        and context is practice_context
                        and closed_window is practice_window
                        and context.get("run") is closing_run
                        and context.get("round_id") == closing_round_id):
                    practice_poll_after = None
                    practice_poll_ticket = None
                    context["poll_ticket"] = None
                    context["poll_timer_id"] = None
            practice_focus_active = False
            if practice_window is closed_window:
                practice_window = None
            if practice_run is context.get("run"):
                practice_run = None
            if practice_context is context:
                practice_context = None
                practice_generation += 1
            update_imitation_strategy_controls()
            return True

        window = PracticeWindow(
            root, tk=tk, ttk=ttk, messagebox=messagebox, image_tk=ImageTk,
            on_launch=on_launch, on_authorize=on_authorize,
            on_manual_action=lambda action: (
                context.get("run") is not None
                and context["run"].submit_manual_action(action) is True
            ),
            on_stop=on_stop, on_close=on_close,
            on_focus_changed=on_focus_changed,
            playstyle_ready=model.ready is True,
            temporal_selected=strategy_snapshot == "Temporal",
            model_digest=model_digest,
            selected_strategy=strategy_snapshot,
            keyboard_policy_available=keyboard_available,
            keyboard_policy_reason=keyboard_reason,
            keyboard_policy_samples=(len(keyboard_snapshot[2])
                                     if keyboard_snapshot[0] is True else 0),
            playstyle_samples=model.sample_count,
            input_session_factory=InputDeviceSession,
            joystick_source=JOYSTICK_SOURCES[0],
            scope_is_current=lambda: practice_scope_is_current(
                generation, context.get("run").host, context.get("run").target,
            ) if context.get("run") is not None and context.get("run").authorized else (
                context is practice_context and practice_generation == generation
                and active_page == "monitor" and not context.get("scope_invalidated")
            ),
            clock=monotonic,
        )
        context["window"] = window
        window_holder["window"] = window
        practice_window = window
        return True

    def practice_strategy_changed(*_args):
        practice_strategy_value[0] = imitation_strategy.get()
        context = practice_context
        if (context is not None and context.get("run") is not None
                and context.get("strategy") != practice_strategy_value[0]
                and context.get("run").is_active):
            stop_active_practice("invalid")

    imitation_strategy.trace_add("write", practice_strategy_changed)

    def open_external(url):
        try:
            opened = webbrowser.open(url, new=2, autoraise=True)
        except (OSError, webbrowser.Error) as error:
            home_feedback.set(f"Could not open the requested link: {error}")
            return
        if opened:
            home_feedback.set("Opened the selected link in your browser.")
        else:
            home_feedback.set("The browser did not confirm opening the selected link.")

    def render_recent_projects():
        for child in recent_project_list.winfo_children():
            child.destroy()
        if not recent_learning_projects:
            recent_empty_state.pack(anchor="w")
            return
        recent_empty_state.pack_forget()
        for entry in recent_learning_projects[:5]:
            label = f"{entry['name']}  ·  {entry['sample_count']} samples"
            ttk.Button(
                recent_project_list, text=label, command=lambda item=entry: load_recent_project(item),
            ).pack(fill="x", pady=2)
        if len(recent_learning_projects) > 5:
            ttk.Label(
                recent_project_list, text=f"Showing 5 of {len(recent_learning_projects)} local projects.",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=(4, 0))

    def show_home_panel():
        home_quick_links.pack_forget()
        home_recent_projects.pack_forget()
        if home_panel_mode.get() == "recent_projects":
            render_recent_projects()
            home_recent_projects.pack(fill="both", expand=True, pady=(8, 0))
        else:
            home_quick_links.pack(fill="both", expand=True, pady=(8, 0))

    def show_home_section(section):
        content = {
            "overview": (
                "Welcome to ShadowPlayer",
                "A local-first player workspace for reviewing authorized views, learning examples, and optional AI assistance.",
                True, True,
            ),
            "learning": (
                "Learning and AI",
                "Signal Catch supports local demonstrations and reviewed assistance. It does not provide external-game training or AI takeover. A selected-window direction is attempted only after a separate confirmation and may be ignored by the target.",
                False, True,
            ),
            "scope": (
                "Safety and scope",
                "The monitor captures only a window you explicitly select. Focus loss, stop, window changes, or closing the app clears the preview. No input is captured from another application.",
                True, False,
            ),
        }.get(section)
        if content is None:
            return
        heading, copy, show_capability, show_learning = content
        home_section_heading.set(heading)
        home_section_copy.set(copy)
        if show_capability:
            home_capability_card.pack(fill="x", pady=4)
        else:
            home_capability_card.pack_forget()
        if show_learning:
            home_learning_card.pack(fill="x", pady=4)
        else:
            home_learning_card.pack_forget()
        for key, button in home_section_buttons.items():
            button.configure(style="Accent.TButton" if key == section else "TButton")

    def show_page(page):
        nonlocal active_page, ai_signal_binding, frame_search_page_revision
        if page not in page_frames or page == active_page:
            return
        if active_page == "learning_data" and not workspace_panel.confirm_pending_changes():
            return
        if one_direction_action_panel is not None:
            try:
                if one_direction_action_panel.state().pending:
                    one_direction_action_panel.invalidate()
            except Exception:
                clear("The one-time direction could not be revalidated after the page changed.")
        frame_search_page_revision += 1
        clear_frame_search("The page changed. Search results were cleared.")
        numeric_selection_epoch[0] += 1
        if export_review_provenance.get():
            export_review_epoch[0] += 1
        clear_location_preview()
        previous_page = active_page
        clear_scene_history()
        clear_numeric_reading()
        ai_review_epoch.invalidate()
        if previous_page == "monitor" and page != "monitor":
            stop_active_practice("page", close_window=True)
            clear_bar_measurement(
                "Monitor was left. Bar selection, colors, and result were cleared; use the existing preview and pause on a newer frame before measuring again.",
                require_new_frame=True,
            )
        if previous_page == "teach" and page != "teach":
            close_teach_round_dialog()
        if (previous_page == "imitate"
                or (previous_page == "learning_data" and page != "imitate")):
            clear_source_policy(
                "The page changed. The temporary source preview and comparison binding were cleared.",
                clear_binding=True,
            )
        if previous_page == "monitor" and page != "monitor":
            cancel_pending_region_selection()
        if previous_page == "monitor" and page != "monitor":
            invalidate_screen_review(
                "The page changed. Screen review results and selected projects were cleared.",
                clear_selection=True,
            )
        if previous_page == "learning_data":
            clear_historical_session(
                "Learning data was left. Historical suggestions and comparison copies were cleared.",
                clear_binding=True,
            )
            invalidate_comparison_view()
            clear_visual_evaluation()
        for action in page_transition_actions(previous_page, page):
            if action == "stop_play":
                if teach_controller is not None:
                    teach_controller.stop("Teach page left; the in-app round and short-term memory were cleared.")
                if imitate_controller is not None:
                    imitate_controller.stop("Imitate page left; the in-app round and short-term memory were cleared.")
            elif action == "pause_scope":
                stop_visual_teaching(
                    "Game Monitor was left; visual teaching stopped and its region permission was cleared."
                )
                if preview_running:
                    pause_monitoring()
                else:
                    status.set("AI assist opened with a paused, user-authorized scope. No new frame was captured.")
            elif action == "clear_scope":
                clear("Page changed; the selected external scope and retained frame were cleared.")
        active_page = page
        update_source_policy_controls()
        if ai_signal_binding is not None:
            ai_signal_binding = None
            update_ai_buttons()
        update_teach_supplement_controls()
        if page in ("monitor", "ai_assist"):
            scope_check_loop.start()
        else:
            scope_check_loop.stop()
        page_frames[page].tkraise()
        for nav_page, button in app_nav_buttons.items():
            button.configure(style="Accent.TButton" if nav_page == page else "TButton")
        if page == "home":
            show_home_panel()
        elif page == "monitor":
            if previous_page == "ai_assist" and frame is not None:
                status.set("AI assist closed. The selected frame is retained but preview remains stopped; choose Start preview to resume.")
                update_monitor_buttons()
            else:
                refresh()
        elif page == "ai_assist":
            update_ai_scope_summary()
            if frame is None:
                status.set("No AI scope is active. Return to Game Monitor and explicitly allow a window or display region.")
        elif page == "learning_data":
            refresh_learning_summary()

    def record_recent_project(path, sample_count):
        nonlocal recent_learning_projects
        try:
            resolved = str(Path(path).resolve())
        except (OSError, RuntimeError):
            home_feedback.set("The learning file was saved or loaded, but its Recent link could not be recorded.")
            return False
        if resolved.startswith(("\\\\", "//")):
            home_feedback.set("Network locations are excluded from Recent learning projects.")
            return False
        try:
            row = {
                "path": resolved,
                "name": Path(resolved).name[:128],
                "sample_count": int(sample_count),
                "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            recent_learning_projects = _valid_recent_projects(
                [row] + [item for item in recent_learning_projects if item["path"] != resolved]
            )
        except Exception:
            home_feedback.set("The learning file was saved or loaded, but its Recent link could not be recorded.")
            return False
        refreshed, _result = run_recent_project_update_safely(
            render_recent_projects,
            lambda: home_feedback.set(
                "The learning file was saved or loaded, but its Recent list could not be refreshed."
            ),
        )
        if not refreshed:
            return False

        def persist_recent_preferences():
            if not home_storage_consent.get():
                return None
            return save_app_preferences(
                preferences_file, home_panel_mode.get(), True, recent_learning_projects,
                display_language=persisted_language,
            )

        persisted, result = run_recent_project_update_safely(
            persist_recent_preferences,
            lambda: home_feedback.set(
                "The learning file was saved or loaded, but its Recent link could not be saved locally."
            ),
        )
        if not persisted:
            return False
        if result is False:
            home_feedback.set(
                "The learning file was saved or loaded, but its Recent link remains session-only."
            )
            return False
        return True

    def revoke_notice_acceptance():
        confirmed = messagebox.askyesno(
            "Withdraw notice acceptance",
            "Invalidate the remembered notice version and close ShadowPlayer? This does not remove projects or preferences. The notice will be shown again next time.",
            parent=root,
        )
        if not confirmed or not workspace_panel.confirm_pending_changes():
            return
        if not invalidate_notice_decision(notice_path):
            messagebox.showerror(
                "Notice decision unchanged",
                "The local decision could not be invalidated safely. ShadowPlayer will stay open.",
                parent=root,
            )
            return
        close_app(skip_unsaved=True)

    def open_about(parent=None):
        return open_about_dialog(parent or root, tk, ttk, open_external, revoke_notice_acceptance)

    def open_settings():
        dialog = tk.Toplevel(root)
        dialog.title("Settings — About, license and privacy")
        dialog.transient(root)
        screen_width, screen_height = dialog.winfo_screenwidth(), dialog.winfo_screenheight()
        width, height, x, y = notice_dialog_geometry(screen_width, screen_height)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.minsize(min(600, width), min(520, height))
        dialog.resizable(True, True)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        panel = ttk.Frame(dialog, padding=12, style="Panel.TFrame")
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        header = ttk.Frame(panel, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Settings · About, license and privacy",
                  style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header,
                  text=f"Notice version {NOTICE_VERSION} · Last updated {NOTICE_LAST_UPDATED}",
                  wraplength=760, justify="left").grid(row=1, column=0, sticky="w", pady=(3, 0))
        base_size = 11
        scale_state = [0]
        reader_font = tkfont.Font(dialog, family="Segoe UI", size=base_size)
        font_controls = ttk.Frame(header, style="Panel.TFrame")
        font_controls.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        ttk.Label(font_controls, text="Text size:").pack(side="left", padx=(0, 4))

        def adjust_settings_text(delta):
            minimum_step = -((base_size - 9) // 2)
            maximum_step = (26 - base_size + 1) // 2
            scale_state[0] = max(minimum_step, min(maximum_step, scale_state[0] + delta))
            reader_font.configure(size=scaled_font_size(base_size, scale_state[0]))

        ttk.Button(font_controls, text="A−", takefocus=True,
                   command=lambda: adjust_settings_text(-1)).pack(side="left", padx=2)
        ttk.Button(font_controls, text="A+", takefocus=True,
                   command=lambda: adjust_settings_text(1)).pack(side="left", padx=2)

        preferences = ttk.LabelFrame(panel, text="Home preferences", padding=8)
        preferences.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        mode = tk.StringVar(value=home_panel_mode.get())
        ttk.Radiobutton(preferences, text="Quick links — guide, Discord, and issue reporting",
                        variable=mode, value="quick_links", takefocus=True).pack(anchor="w", pady=2)
        ttk.Radiobutton(preferences, text="Recent learning projects — local ZIP shortcuts",
                        variable=mode, value="recent_projects", takefocus=True).pack(anchor="w", pady=2)
        language_names = language.LANGUAGE_NAMES
        current_language = language.current()
        if current_language not in language_names:
            current_language = "en-US"
        display_language_choice = tk.StringVar(
            value=language_names[current_language],
        )
        ttk.Label(preferences, text="Display language").pack(anchor="w", pady=(5, 2))
        ttk.Combobox(
            preferences, name="display_language", textvariable=display_language_choice,
            values=tuple(language_names.values()), state="readonly", takefocus=True,
        ).pack(fill="x", pady=(0, 4))
        consent = tk.BooleanVar(value=home_storage_consent.get())
        ttk.Checkbutton(
            preferences,
            text="Save home and display language preferences and recent local ZIP metadata on this device",
            variable=consent, takefocus=True,
        ).pack(anchor="w", pady=(6, 2))
        ttk.Label(
            preferences,
            text="This setting is independent of the startup notice. When off, recent project metadata stays in this session.",
            wraplength=760, justify="left",
        ).pack(anchor="w", pady=(2, 0))

        data_group = ttk.LabelFrame(panel, text="Privacy and data use — scroll to read", padding=6)
        data_group.grid(row=2, column=0, sticky="nsew", pady=6)
        data_group.columnconfigure(0, weight=1)
        data_group.rowconfigure(0, weight=1)
        data_text = tk.Text(
            data_group, wrap="word", font=reader_font, takefocus=True,
            bg="#111516", fg="#E3ECEE", insertbackground="#FFFFFF",
            relief="flat", padx=8, pady=8,
        )
        data_scroll = ttk.Scrollbar(data_group, orient="vertical", command=data_text.yview)
        data_text.configure(yscrollcommand=data_scroll.set)
        data_text.grid(row=0, column=0, sticky="nsew")
        data_scroll.grid(row=0, column=1, sticky="ns")
        data_text.insert(
            "1.0", language.lines(build_settings_data_summary(datetime.now().year)),
        )
        data_text.configure(state="disabled")

        def focus_next(_event=None):
            data_text.tk_focusNext().focus_set()
            return "break"

        def focus_previous(_event=None):
            data_text.tk_focusPrev().focus_set()
            return "break"

        data_text.bind("<Tab>", focus_next)
        data_text.bind("<Shift-Tab>", focus_previous)

        link_row = ttk.Frame(panel, style="Panel.TFrame")
        link_row.grid(row=3, column=0, sticky="ew", pady=(3, 4))
        for index, (label, url) in enumerate(LEGAL_LINKS):
            ttk.Button(link_row, text=label, takefocus=True,
                       command=lambda address=url: open_external(address)).grid(
                row=0, column=index, sticky="ew", padx=2,
            )
            link_row.columnconfigure(index, weight=1)

        def clear_recent_metadata():
            if not recent_learning_projects:
                home_feedback.set("There are no recent project links to clear.")
                return
            if not messagebox.askyesno(
                "Clear recent project links",
                "Remove only the recent ZIP path list from ShadowPlayer? The ZIP files themselves will not be changed.",
                parent=dialog,
            ):
                return
            if home_storage_consent.get():
                try:
                    saved = save_app_preferences(
                        preferences_file, home_panel_mode.get(), True, [],
                        display_language=persisted_language,
                    )
                except (OSError, ValueError, TypeError) as error:
                    messagebox.showerror("Could not clear recent links", str(error), parent=dialog)
                    return
                if not saved:
                    messagebox.showerror(
                        "Could not clear recent links",
                        "Local preference storage is unavailable; no stored history was changed.",
                        parent=dialog,
                    )
                    return
            recent_learning_projects.clear()
            render_recent_projects()
            home_feedback.set("Recent project links cleared. The ZIP files were not changed.")

        footer = ttk.Frame(panel, style="Panel.TFrame")
        footer.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(footer, text="About / license and privacy…", takefocus=True,
                   command=lambda: open_about()).pack(side="left", padx=(0, 4))
        ttk.Button(footer, text="Clear recent project links…", takefocus=True,
                   command=clear_recent_metadata).pack(side="left", padx=4)

        def save_settings():
            nonlocal persisted_language
            try:
                selected_display_language = _display_language_code_for_name(
                    display_language_choice.get(), language_names,
                )
            except ValueError:
                home_feedback.set("Choose a supported display language.")
                return
            previous_storage_consent = home_storage_consent.get()
            home_panel_mode.set(mode.get() if mode.get() in HOME_PANEL_MODES else "quick_links")
            home_storage_consent.set(consent.get())
            write_succeeded = False
            try:
                persisted = save_app_preferences(
                    preferences_file, home_panel_mode.get(), home_storage_consent.get(),
                    recent_learning_projects,
                    display_language=(
                        selected_display_language if home_storage_consent.get() else None
                    ),
                )
                write_succeeded = persisted is True
            except (OSError, ValueError, TypeError) as error:
                home_feedback.set(f"Settings apply for this session; local save failed: {error}")
            else:
                if persisted:
                    home_feedback.set(
                        "Home preference saved locally with consent." if consent.get()
                        else "Storage consent is off; the selected preference applies to this session only."
                    )
                else:
                    home_feedback.set("Settings apply for this session; local preferences storage is unavailable.")
            if not home_storage_consent.get():
                persisted_language = None
            elif write_succeeded:
                persisted_language = selected_display_language
            elif not previous_storage_consent:
                persisted_language = None
            _apply_display_language_choice(
                display_language_choice.get(), language, language_controller,
            )
            show_home_panel()
            dialog.destroy()

        ttk.Button(footer, text="Close", takefocus=True,
                   command=dialog.destroy).pack(side="right")
        ttk.Button(footer, text="Save", style="Accent.TButton", takefocus=True,
                   command=save_settings).pack(side="right", padx=4)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.after(0, data_text.focus_set)

    def replace_learning_model(candidate, path, base, *, projects=()):
        if (hasattr(candidate, "play_style")
                and hasattr(candidate, "temporal_policy")
                and (hasattr(candidate, "visual_examples")
                     or hasattr(candidate, "visual_projects"))):
            replacement_model = candidate.play_style
            replacement_temporal = candidate.temporal_policy
            category = candidate.provenance.source_category
        elif hasattr(candidate, "model") and hasattr(candidate, "temporal_model"):
            replacement_model = candidate.model
            replacement_temporal = candidate.temporal_model
            category = candidate.source_category
        else:
            replacement_model = candidate
            replacement_temporal = None
            category = getattr(candidate, "source_category", "unknown")
        if type(category) is not str or category not in SOURCE_CATEGORIES:
            category = "unknown"
        source = str(Path(path).resolve()) if replacement_model is not None else None
        examples = review_examples_for_candidate(candidate) if replacement_model is not None else ()
        install_prepared_learning_state(
            base, replacement_model=replacement_model, replacement_temporal=replacement_temporal,
            replacement_examples=examples, source=source, category=category,
            projects=projects, clear_scope=True,
        )

    @guard_learning_change
    def apply_learning_candidate(candidate, path):
        """Confirm and install a validated learning package once."""
        base = learning_replacement_snapshot()
        is_visual_bundle = (
            hasattr(candidate, "play_style") and hasattr(candidate, "temporal_policy")
            and (hasattr(candidate, "visual_examples") or hasattr(candidate, "visual_projects"))
            and hasattr(candidate, "provenance")
        )
        projects = ()
        if is_visual_bundle:
            project_rows = visual_bundle_project_groups(candidate)
            projects = (
                _prepare_visual_project_import(project_rows) if hasattr(candidate, "visual_projects")
                else _prepare_visual_import(project_rows[0]) if project_rows else ()
            )
            if candidate.play_style is None and not projects:
                status.set("The bundle contains no learning data to import.")
                return False
            preview = format_learning_candidate_preview(
                candidate, path, imitation_strategy.get(),
                configured_secrets=current_configured_secrets(),
            )
            if hasattr(candidate, "visual_projects"):
                confirmed = confirm_scrolled_preview(
                    tk, ttk, root,
                    "Review validated v8 learning bundle" if getattr(candidate, "review_provenance", None) is not None
                    else "Review validated v7 learning bundle", preview,
                )
            else:
                confirmed = messagebox.askokcancel(
                    "Review validated v8 learning bundle"
                    if getattr(candidate, "review_provenance", None) is not None
                    else "Review validated v6 learning bundle", preview, parent=root,
                )
        else:
            confirmed = messagebox.askokcancel(
                "Replace local learning data",
                format_learning_candidate_preview(candidate, path, imitation_strategy.get()),
                parent=root,
            )
            if confirmed_learning_candidate(model, candidate, confirmed) is model:
                confirmed = False
        if confirmed is not True:
            status.set("Learning ZIP load cancelled. The current learning data was kept.")
            return False
        if is_visual_bundle and _contains_configured_secret(
                [row.confirmed_label for rows in project_rows for row in rows],
                current_configured_secrets()):
            status.set("A visual label contains configured sensitive data. The import was stopped.")
            return False
        try:
            replace_learning_model(candidate, path, base, projects=projects)
        except ControllerPolicyRollbackError:
            status.set("The update could not be fully restored. Reopen the stopped controller or project.")
            return False
        except (OSError, ValueError, TypeError, MemoryError, RuntimeError) as error:
            status.set("The learning package was not installed. " +
                       _safe_configured_text(str(error), current_configured_secrets()))
            return False
        refreshed = refresh_committed_learning_state()
        try:
            row_count = candidate.sample_count
            record_recent_project(path, row_count)
            if refreshed:
                status.set(
                    f"Loaded {row_count} PlayStyle row(s) and {len(projects)} visual project(s). "
                    "The selected strategy was kept. Select and authorize a window again to use it."
                )
        except Exception:
            status.set("The learning data was loaded. The Recent list could not refresh.")
        return True

    def load_recent_project(entry):
        if not prepare_learning_file_dialog():
            home_feedback.set("The learning project was not opened because capture could not be safely paused.")
            return
        try:
            base = learning_replacement_snapshot()
            loaded = load_local_learning_package(entry["path"])
            now = learning_replacement_snapshot()
            if now[:2] != base[:2]:
                raise RuntimeError("The learning data changed before the recent project was opened.")
            applied = apply_learning_candidate(loaded, entry["path"])
        except (OSError, ValueError, TypeError, MemoryError, RuntimeError):
            home_feedback.set("The recent project could not be loaded. Preview remains paused.")
            return
        if applied:
            home_feedback.set(f"Loaded {Path(entry['path']).name} from Recent learning projects.")
        else:
            home_feedback.set("The recent project was not loaded. Preview remains paused.")

    def clear_reading_baseline(*, invalidate_pending=True, preserve_numeric=False):
        if not preserve_numeric:
            clear_numeric_reading()
        nonlocal reading_baseline, reading_baseline_scope
        nonlocal reading_baseline_frame_id, reading_baseline_captured_at_ms
        nonlocal reading_baseline_revision
        if reading_baseline is not None:
            reading_baseline.close()
        reading_baseline = None
        reading_baseline_scope = None
        reading_baseline_frame_id = None
        reading_baseline_captured_at_ms = None
        if invalidate_pending:
            reading_baseline_revision += 1

    def current_reading_scope_key():
        target_key = None
        if target is not None:
            target_key = (
                id(target), target.handle, target.pid, target.thread,
                target.title, target.kind, tuple(target.size), target.geometry,
            )
        return (
            visual_scope_generation,
            target_key,
            source_label,
            tuple(source_rect) if source_rect is not None else None,
            tuple(source_size) if source_size is not None else None,
            tuple(frame.size) if frame is not None else None,
            tuple(vision_masks),
        )

    def set_local_change_details(value):
        try:
            local_change_details_text.configure(state="normal")
            local_change_details_text.delete("1.0", "end")
            if value:
                local_change_details_text.insert("1.0", value)
            local_change_details_text.configure(state="disabled")
        except Exception:
            pass

    def update_local_change_controls():
        available = bool(
            active_page == "monitor" and target is not None and frame is not None
            and visual_scope_mode == "selected_window"
            and source_rect is not None and source_size is not None
            and type(visual_frame_id) is int and visual_frame_id > 0
            and type(visual_frame_captured_at_ms) is int
            and visual_frame_captured_at_ms >= 0
        )
        reference_matches = bool(
            local_change_reference is not None
            and local_change_reference["scope_key"] == current_reading_scope_key()
        )
        frame_is_newer = bool(
            reference_matches and visual_frame_id > local_change_reference["frame_id"]
            and visual_frame_id > local_change_reference["last_attempted_frame_id"]
            and visual_frame_captured_at_ms > local_change_reference["captured_at_ms"]
        )
        local_change_save_button.configure(
            state="normal" if available and not local_change_busy else "disabled",
        )
        local_change_compare_button.configure(
            state="normal" if available and frame_is_newer and not local_change_busy else "disabled",
        )
        local_change_clear_button.configure(
            state="normal" if (local_change_reference is not None
                               or local_change_result is not None
                               or local_change_busy) else "disabled",
        )
        local_change_details_button.configure(
            state="normal" if local_change_result is not None else "disabled",
            text=("Hide comparison details" if local_change_details_frame.winfo_manager()
                  else "Show comparison details"),
        )

    def local_change_scope_is_current(expected_scope_key, *, allow_ai_page=False):
        allowed_pages = ("monitor", "ai_assist") if allow_ai_page else ("monitor",)
        return bool(
            active_page in allowed_pages and target is not None and frame is not None
            and visual_scope_mode == "selected_window"
            and current_reading_scope_key() == expected_scope_key
            and foreground_scope_is_current(api, target)
        )

    bar_direction_tokens = {
        "Left to right": "left_to_right",
        "Right to left": "right_to_left",
        "Top to bottom": "top_to_bottom",
        "Bottom to top": "bottom_to_top",
    }
    bar_direction_edges = {
        "left_to_right": ("left edge", "right edge"),
        "right_to_left": ("right edge", "left edge"),
        "top_to_bottom": ("top edge", "bottom edge"),
        "bottom_to_top": ("bottom edge", "top edge"),
    }

    def set_bar_measurement_form(region=None, direction=None):
        bar_form_update[0] = True
        try:
            bar_direction_var.set(next(
                (label for label, token in bar_direction_tokens.items()
                 if token == direction),
                "",
            ))
            if region is None:
                bar_x_var.set("")
                bar_y_var.set("")
                bar_width_var.set("")
                bar_height_var.set("")
            else:
                x0, y0, x1, y1 = region
                bar_x_var.set(str(x0))
                bar_y_var.set(str(y0))
                bar_width_var.set(str(x1 - x0))
                bar_height_var.set(str(y1 - y0))
        finally:
            bar_form_update[0] = False

    def bar_selection_conflicts(*, allow_bar_gesture=False):
        try:
            practice_active = bool(
                practice_window is not None
                or (practice_run is not None and practice_run.is_active)
            )
            visual_recording = visual_project.recorder.state == "recording"
            visual_permission_pending = visual_teach_consent.get() is True
        except Exception:
            return True
        return bool(
            crop_mode or mask_mode or visual_region_mode or visual_recording
            or visual_permission_pending or practice_active
            or (bar_measurement_mode and not allow_bar_gesture)
            or (start is not None and not allow_bar_gesture)
        )

    def current_bar_measurement_context(*, allow_bar_gesture=False):
        if frame is None or target is None:
            return None
        try:
            scope_key = current_reading_scope_key()
            foreground_current = local_change_scope_is_current(scope_key)
            if not bar_measurement_context_is_current(
                page=active_page,
                scope_mode=visual_scope_mode,
                target_present=target is not None,
                image_present=frame is not None,
                preview_running=preview_running,
                foreground_current=foreground_current,
                source_rect=source_rect,
                source_size=source_size,
                image_size=tuple(frame.size),
                frame_id=visual_frame_id,
                captured_at_ms=visual_frame_captured_at_ms,
                expected_scope=scope_key,
                current_scope=current_reading_scope_key(),
                minimum_frame_id=bar_measurement_state.minimum_frame_id,
                selection_conflict=bar_selection_conflicts(
                    allow_bar_gesture=allow_bar_gesture,
                ),
            ):
                return None
            token = _bar_measurement_frame_token(
                scope_key, visual_frame_id, visual_frame_captured_at_ms, frame,
            )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            return None
        if token != bar_measurement_state.current:
            return None
        return token, frame, scope_key, tuple(vision_masks)

    def bar_operation_is_current(snapshot, generation, *, sample=None,
                                 calibration=None, role_revision=None,
                                 allow_bar_gesture=False):
        current = current_bar_measurement_context(
            allow_bar_gesture=allow_bar_gesture,
        )
        if (snapshot is None or current is None
                or current[0] != snapshot[0]
                or current[1] is not snapshot[1]
                or current[2] != snapshot[2]
                or current[3] != snapshot[3]
                or generation != bar_measurement_generation
                or bar_measurement_state.current != snapshot[0]):
            return False
        if sample is not None and (
                sample is not bar_measurement_state.sample
                or bar_measurement_state.sample_token != snapshot[0]):
            return False
        if calibration is not None and calibration is not bar_measurement_state.calibration:
            return False
        if role_revision is not None and role_revision != bar_roles_revision[0]:
            return False
        return True

    def clear_bar_measurement(message=None, *, require_new_frame=False):
        nonlocal bar_measurement_generation, bar_measurement_mode, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation
        nonlocal bar_selection_masks
        bar_measurement_generation += 1
        was_selecting = bar_measurement_mode
        bar_measurement_mode = False
        bar_selection_start = None
        bar_selection_snapshot = None
        bar_selection_generation = None
        bar_selection_masks = ()
        if was_selecting:
            canvas.delete("bar-outline")
        canvas.delete("bar-measurement")
        current_frame_id = visual_frame_id if type(visual_frame_id) is int else None
        current_context = current_bar_measurement_context()
        current_scope = current_context[2] if current_context is not None else None
        current_scope_minimum = bar_measurement_state.minimum_frame_id
        if (current_scope is not None
                and bar_measurement_state._minimum_source_fingerprint is not None
                and bar_measurement_state._minimum_source_fingerprint
                != _bar_measurement_source_fingerprint(current_scope)):
            current_scope_minimum = 0
        barrier = _bar_measurement_clear_frame_barrier(
            current_scope_minimum, current_frame_id,
            require_new_frame=require_new_frame,
            blocked_scope=bar_measurement_state.blocked_scope,
        )
        must_wait_for_new_frame = barrier is not None
        bar_measurement_state.reset(
            require_frame_after=barrier, scope_key=current_scope,
        )
        if (not must_wait_for_new_frame and current_context is not None
                and active_page == "monitor"):
            try:
                bar_measurement_state.bind_frame(
                    current_context[2], current_context[0].frame_id,
                    current_context[0].captured_at_ms, current_context[1],
                )
            except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                pass
        set_bar_measurement_form()
        if bar_roles_confirmed.get() is not False:
            bar_roles_confirmed.set(False)
        bar_sample_text.set("No endpoint colors sampled.")
        status_message = (
            message or "Bar selection, colors, and result cleared. No image was retained by this panel."
        )
        if must_wait_for_new_frame:
            status_message += (
                " A newer authorized frame is still required before this tool can be used."
            )
        bar_measurement_status.set(status_message)
        update_bar_measurement_controls()

    def bar_measurement_form_changed(kind="rectangle"):
        nonlocal bar_measurement_generation, bar_measurement_mode, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        if bar_form_update[0]:
            return
        previous_region = bar_measurement_state.region
        bar_measurement_generation += 1
        was_selecting = bar_measurement_mode
        bar_measurement_mode = False
        bar_selection_start = None
        bar_selection_snapshot = None
        bar_selection_generation = None
        bar_selection_masks = ()
        if was_selecting:
            canvas.delete("bar-outline")
        canvas.delete("bar-measurement")
        bar_measurement_state.clear_sample_and_calibration()
        bar_measurement_state.region = None
        selected_direction = bar_direction_tokens.get(bar_direction_var.get())
        bar_measurement_state.direction = selected_direction
        if (kind == "direction" and previous_region is not None
                and selected_direction is not None):
            context = current_bar_measurement_context()
            if context is not None:
                operation_generation = bar_measurement_generation
                try:
                    bar_measurement_state.set_region(previous_region, selected_direction)
                    displayed = draw_bar_measurement_region(previous_region)
                except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                    displayed = False
                if (not displayed
                        or not bar_operation_is_current(context, operation_generation)
                        or bar_measurement_state.region != previous_region
                        or bar_measurement_state.direction != selected_direction):
                    if operation_generation == bar_measurement_generation:
                        bar_measurement_state.region = None
                        bar_measurement_state.direction = None
                        canvas.delete("bar-measurement")
                    return
        if bar_roles_confirmed.get() is not False:
            bar_roles_confirmed.set(False)
        bar_sample_text.set(
            "Selection or direction changed. Sample endpoint colors again; prior calibration was discarded."
        )
        bar_measurement_status.set(
            "The prior calibration and estimate were cleared. Apply or draw the rectangle, then sample explicitly."
        )
        update_bar_measurement_controls()

    def bar_frame_was_bound(result):
        nonlocal bar_measurement_generation, bar_measurement_mode, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        if result == "same":
            return
        bar_measurement_generation += 1
        if (bar_measurement_mode or bar_selection_snapshot is not None
                or bar_selection_start is not None):
            bar_measurement_mode = False
            bar_selection_start = None
            bar_selection_snapshot = None
            bar_selection_generation = None
            bar_selection_masks = ()
            canvas.delete("bar-outline")
        if result in ("scope_changed", "invalid", "blocked"):
            canvas.delete("bar-measurement")
            set_bar_measurement_form()
            bar_roles_confirmed.set(False)
            bar_sample_text.set("No endpoint colors sampled.")
            bar_measurement_status.set(
                "Unknown — authorization, geometry, frame order, or masks changed. Clear the selection and authorize a fresh window frame."
            )
        elif result == "await_new_frame":
            bar_measurement_status.set(
                "Unknown — this retained frame predates the current Monitor visit. Use the existing preview, then pause on a newer authorized frame."
            )
        elif result == "new_frame":
            bar_roles_confirmed.set(False)
            calibration = bar_measurement_state.calibration
            if calibration is None:
                bar_sample_text.set("The previous sample and estimate were cleared for this newer authorized frame.")
            else:
                first_edge, last_edge = bar_direction_edges[calibration.direction]
                bar_sample_text.set(
                    f"Confirmed colors remain bound to calibration frame "
                    f"{bar_measurement_state.calibration_token.frame_id}: fill RGB "
                    f"{calibration.fill_rgb} at {first_edge}; background RGB "
                    f"{calibration.background_rgb} at {last_edge}."
                )
            bar_measurement_status.set(
                f"New authorized frame {visual_frame_id} arrived. The previous estimate was cleared. "
                "Pause the existing preview, then explicitly measure this snapshot."
                if preview_running else
                f"Paused snapshot frame {visual_frame_id} is ready. Measure it explicitly against the confirmed calibration."
            )
        elif result == "ready":
            bar_measurement_status.set(
                f"Authorized paused snapshot frame {visual_frame_id} is available. No bar region or colors have been selected."
            )

    def draw_bar_measurement_region(region):
        canvas.delete("bar-measurement")
        if (type(region) is not tuple or len(region) != 4
                or any(type(value) is not int for value in region)
                or frame is None or photo is None):
            return False
        x0, y0, x1, y1 = region
        try:
            width, height = tuple(frame.size)
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                return False
            canvas.create_rectangle(
                x0 * photo.width() / width, y0 * photo.height() / height,
                x1 * photo.width() / width, y1 * photo.height() / height,
                outline="#E7BD70", width=2, tags="bar-measurement",
            )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            canvas.delete("bar-measurement")
            return False
        return True

    def sync_bar_measurement_frame():
        if frame is None:
            return
        try:
            result = bar_measurement_state.bind_frame(
                current_reading_scope_key(), visual_frame_id,
                visual_frame_captured_at_ms, frame,
            )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            result = "invalid"
        bar_frame_was_bound(result)
        try:
            bar_scope_current = bool(
                bar_measurement_state.current is not None
                and local_change_scope_is_current(
                    bar_measurement_state.current.scope_key,
                )
            )
        except Exception:
            bar_scope_current = False
        if (bar_measurement_state.region is not None and photo is not None
                and bar_measurement_context_is_current(
                    page=active_page, scope_mode=visual_scope_mode,
                    target_present=target is not None, image_present=frame is not None,
                    preview_running=preview_running,
                    foreground_current=bar_scope_current,
                    source_rect=source_rect, source_size=source_size,
                    image_size=tuple(frame.size), frame_id=visual_frame_id,
                    captured_at_ms=visual_frame_captured_at_ms,
                    expected_scope=bar_measurement_state.current.scope_key,
                    current_scope=current_reading_scope_key(),
                    minimum_frame_id=bar_measurement_state.minimum_frame_id,
                    selection_conflict=False,
                )):
            draw_bar_measurement_region(bar_measurement_state.region)
        update_bar_measurement_controls()

    def update_bar_measurement_controls():
        context = current_bar_measurement_context()
        direction = bar_direction_tokens.get(bar_direction_var.get())
        region = bar_measurement_state.region
        selection_ready = bool(context is not None and direction is not None)
        rectangle_ready = bool(context is not None and region is not None
                               and direction == bar_measurement_state.direction)
        sample_ready = bool(rectangle_ready and bar_measurement_state.sample is None)
        confirm_ready = bool(
            rectangle_ready and bar_measurement_state.sample is not None
            and bar_measurement_state.sample_token == context[0]
            and bar_roles_confirmed.get() is True
        )
        calibration_token = bar_measurement_state.calibration_token
        measure_ready = bool(
            rectangle_ready and bar_measurement_state.calibration is not None
            and calibration_token is not None
            and context[0].scope_key == calibration_token.scope_key
            and context[0].image_size == calibration_token.image_size
            and context[0].frame_id > calibration_token.frame_id
            and context[0].captured_at_ms > calibration_token.captured_at_ms
        )
        bar_select_button.configure(state="normal" if selection_ready else "disabled")
        bar_apply_button.configure(state="normal" if selection_ready else "disabled")
        bar_sample_button.configure(state="normal" if sample_ready else "disabled")
        bar_calibrate_button.configure(state="normal" if confirm_ready else "disabled")
        bar_measure_button.configure(state="normal" if measure_ready else "disabled")
        has_bar_values = bool(
            region is not None or bar_measurement_state.sample is not None
            or bar_measurement_state.calibration is not None
            or bar_measurement_state.measurement is not None or bar_measurement_mode
        )
        bar_clear_button.configure(state="normal" if has_bar_values else "disabled")

    def bar_roles_changed():
        bar_roles_revision[0] += 1
        update_bar_measurement_controls()

    def toggle_bar_measurement_panel():
        if bar_measurement_panel.winfo_manager():
            cancel_bar_measurement_gesture()
            bar_measurement_panel.pack_forget()
            bar_measurement_toggle.configure(text="Measure bar fill…")
        else:
            bar_measurement_panel.pack(
                fill="x", pady=(0, 8), before=learning_toolbar,
            )
            bar_measurement_toggle.configure(text="Hide bar measurement")
        update_bar_measurement_controls()

    def begin_bar_measurement_selection():
        nonlocal bar_measurement_mode, bar_measurement_generation, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        direction = bar_direction_tokens.get(bar_direction_var.get())
        if direction is None:
            bar_measurement_status.set("Choose where the fill starts before drawing the rectangle.")
            return
        context = current_bar_measurement_context()
        if context is None:
            bar_measurement_status.set(
                "Unknown — pause a selected-window preview on the Monitor page and verify its authorization first."
            )
            return
        if visual_scope_mode != "selected_window":
            bar_measurement_status.set("Single-frame screen selection cannot be used for bar measurement.")
            return
        bar_measurement_state.prepare_sampling()
        bar_measurement_state.region = None
        bar_measurement_state.direction = direction
        bar_measurement_generation += 1
        bar_measurement_mode = True
        bar_selection_start = None
        bar_selection_snapshot = None
        bar_selection_generation = None
        bar_selection_masks = ()
        bar_roles_confirmed.set(False)
        set_bar_measurement_form(None, direction)
        bar_sample_text.set("New selection started. Previous endpoint roles and estimates were cleared.")
        canvas.delete("bar-outline")
        canvas.delete("bar-measurement")
        bar_measurement_status.set(
            "Drag an inner rectangle wholly inside the displayed image. Coordinates map inward to source pixels."
        )
        update_bar_measurement_controls()

    def cancel_bar_measurement_gesture():
        nonlocal bar_measurement_generation
        nonlocal bar_measurement_mode, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        if (not bar_measurement_mode and bar_selection_snapshot is None
                and bar_selection_start is None):
            return
        bar_measurement_generation += 1
        bar_measurement_mode = False
        bar_selection_start = None
        bar_selection_snapshot = None
        bar_selection_generation = None
        bar_selection_masks = ()
        canvas.delete("bar-outline")
        bar_measurement_status.set(
            "Rectangle gesture cancelled. No pixels were sampled or retained."
        )
        update_bar_measurement_controls()

    def apply_bar_measurement_rectangle():
        nonlocal bar_measurement_generation
        context = current_bar_measurement_context()
        direction = bar_direction_tokens.get(bar_direction_var.get())
        if context is None or direction is None:
            clear_bar_measurement(
                "Unknown — choose a direction and obtain a newer authorized paused snapshot if the scope expired.",
                require_new_frame=True,
            )
            return
        try:
            values = tuple(variable.get() for variable in (
                bar_x_var, bar_y_var, bar_width_var, bar_height_var,
            ))
            if any(not value or not value.isascii() or not value.isdecimal() for value in values):
                raise ValueError("Enter nonnegative ASCII pixel integers for X, Y, Width, and Height.")
            x, y, width, height = (int(value) for value in values)
            region = (x, y, x + width, y + height)
            bar_measurement_state.set_region(region, direction)
        except (OverflowError, TypeError, ValueError):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_measurement_status.set(
                "Unknown — the inner rectangle is invalid. Use integer source pixels fully inside the image."
            )
            update_bar_measurement_controls()
            return
        bar_measurement_generation += 1
        generation = bar_measurement_generation
        bar_roles_confirmed.set(False)
        if (not draw_bar_measurement_region(region)
                or not bar_operation_is_current(context, generation)
                or bar_measurement_state.region != region
                or bar_measurement_state.direction != direction):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("The rectangle could not be displayed for the current authorized frame.")
            bar_measurement_status.set(
                "Unknown — the frame or selection changed while applying the rectangle. Apply it again on a current paused frame."
            )
            update_bar_measurement_controls()
            return
        bar_sample_text.set("Rectangle applied. Sampling endpoint colors is a separate action.")
        bar_measurement_status.set(
            f"Selected source pixels {region}. No image has been sampled by the bar tool yet."
        )
        update_bar_measurement_controls()

    def finish_bar_measurement_selection(
        first, end, expected_token, expected_masks, generation,
    ):
        nonlocal bar_measurement_mode, bar_measurement_generation, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        bar_measurement_mode = False
        bar_selection_start = None
        bar_selection_snapshot = None
        bar_selection_generation = None
        bar_selection_masks = ()
        if (photo is None or frame is None
                or any(type(value) is not int for value in (*first, *end))
                or not (0 <= end[0] < photo.width() and 0 <= end[1] < photo.height())):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("Rectangle cancelled; no endpoint colors were sampled.")
            bar_measurement_status.set("Keep the complete drag inside the displayed image and try again.")
            update_bar_measurement_controls()
            return
        context = current_bar_measurement_context()
        direction = bar_direction_tokens.get(bar_direction_var.get())
        if (context is None or direction is None
                or context[0] != expected_token
                or context[3] != expected_masks
                or not bar_operation_is_current(context, generation)):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("Selection expired; no endpoint colors were sampled.")
            bar_measurement_status.set(
                "Unknown — the source or paused snapshot changed. Re-authorize or pause on a newer frame."
            )
            update_bar_measurement_controls()
            return
        try:
            region = selection(
                first, end, (photo.width(), photo.height()), frame.size,
            )
            bar_measurement_state.set_region(region, direction)
        except (TypeError, ValueError):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("Rectangle rejected; no endpoint colors were sampled.")
            bar_measurement_status.set(
                "Unknown — draw a larger in-bounds inner rectangle and explicitly apply it."
            )
            update_bar_measurement_controls()
            return
        if (not bar_operation_is_current(context, generation)
                or bar_direction_tokens.get(bar_direction_var.get()) != direction):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("Selection expired; no endpoint colors were sampled.")
            bar_measurement_status.set(
                "Unknown — the authorization or selection changed before the rectangle could be accepted."
            )
            update_bar_measurement_controls()
            return
        bar_measurement_generation += 1
        generation = bar_measurement_generation
        bar_roles_confirmed.set(False)
        set_bar_measurement_form(region, direction)
        if (not draw_bar_measurement_region(region)
                or not bar_operation_is_current(context, generation)
                or bar_measurement_state.region != region
                or bar_measurement_state.direction != direction):
            bar_measurement_generation += 1
            bar_measurement_state.prepare_sampling()
            bar_measurement_state.region = None
            bar_measurement_state.direction = None
            canvas.delete("bar-measurement")
            bar_roles_confirmed.set(False)
            bar_sample_text.set("The rectangle could not be displayed for the current authorized frame.")
            bar_measurement_status.set(
                "Unknown — the authorization or selection changed while displaying the rectangle. Draw it again on a current paused frame."
            )
            update_bar_measurement_controls()
            return
        bar_sample_text.set("Rectangle selected. Sampling endpoint colors remains a separate explicit action.")
        bar_measurement_status.set(
            f"Selected source pixels {region} from paused snapshot {visual_frame_id}. No new capture was made."
        )
        update_bar_measurement_controls()

    def sample_current_bar():
        nonlocal bar_measurement_generation
        context = current_bar_measurement_context()
        state = bar_measurement_state
        if (context is None or state.region is None or state.direction is None
                or bar_direction_tokens.get(bar_direction_var.get()) != state.direction):
            clear_bar_measurement(
                "Unknown — apply a current inner rectangle and direction. Obtain a newer paused frame if the prior scope expired.",
                require_new_frame=True,
            )
            return
        region, direction = state.region, state.direction
        bar_measurement_generation += 1
        generation = bar_measurement_generation
        state.prepare_sampling()
        bar_roles_confirmed.set(False)
        bar_sample_text.set("Sampling in progress. No image will be retained by the result.")
        bar_measurement_status.set("Inspecting the selected, already retained rectangle only.")
        try:
            candidate = sample_bar(context[1], region, direction, masks=context[3])
            if (not bar_operation_is_current(
                    context, generation, allow_bar_gesture=False)
                    or state.region != region or state.direction != direction
                    or bar_direction_tokens.get(bar_direction_var.get()) != direction):
                raise RuntimeError("The authorized bar sample became stale")
            state.accept_sample(candidate, context[0])
        except Exception as error:
            if (not bar_operation_is_current(context, generation)
                    or state.region != region or state.direction != direction):
                return
            state.prepare_sampling()
            bar_sample_text.set("No endpoint colors were retained. Sample again on a valid paused frame.")
            bar_measurement_status.set(format_bar_refusal(getattr(error, "code", None)))
            update_bar_measurement_controls()
            return
        if (not bar_operation_is_current(context, generation, sample=candidate)
                or state.region != region or state.direction != direction):
            return
        first_edge, last_edge = bar_direction_edges[direction]
        bar_sample_text.set(
            f"Provisional by direction only — first edge ({first_edge}) RGB {candidate.fill_rgb}; "
            f"last edge ({last_edge}) RGB {candidate.background_rgb}. "
            f"Preview {candidate.preview.filled_pixels} / {candidate.axis_length} px "
            f"({candidate.preview.ratio * 100:.2f}%). Reversing direction can invert this estimate."
        )
        if (not bar_operation_is_current(context, generation, sample=candidate)
                or state.region != region or state.direction != direction):
            return
        bar_measurement_status.set(
            f"Sampled paused snapshot frame {context[0].frame_id} at +{context[0].captured_at_ms:,} ms. "
            "Confirm the endpoint roles explicitly; this preview is not a confirmed reading."
        )
        update_bar_measurement_controls()

    def confirm_bar_colors_and_calibrate():
        nonlocal bar_measurement_generation
        context = current_bar_measurement_context()
        state = bar_measurement_state
        sample = state.sample
        if context is None:
            clear_bar_measurement(
                "Unknown — authorization or pause state changed. Obtain a newer authorized paused frame.",
                require_new_frame=True,
            )
            return
        if (sample is None or state.sample_token != context[0]
                or bar_roles_confirmed.get() is not True
                or bar_direction_tokens.get(bar_direction_var.get()) != state.direction):
            bar_measurement_status.set(
                "Unknown — explicitly confirm the sampled endpoint roles on this same paused frame."
            )
            return
        region, direction = state.region, state.direction
        generation = bar_measurement_generation
        role_revision = bar_roles_revision[0]
        try:
            calibration = calibrate_bar(
                context[1], region, direction,
                roles_confirmed=bar_roles_confirmed.get() is True,
                masks=context[3],
            )
            if (not bar_operation_is_current(
                    context, generation, sample=sample,
                    role_revision=role_revision)
                    or bar_roles_confirmed.get() is not True
                    or state.region != region or state.direction != direction
                    or bar_direction_tokens.get(bar_direction_var.get()) != direction):
                raise RuntimeError("The color confirmation became stale")
            state.accept_calibration(
                calibration, sample, context[0],
                roles_confirmed=bar_roles_confirmed.get() is True,
            )
        except Exception as error:
            if (not bar_operation_is_current(
                    context, generation, sample=sample,
                    role_revision=role_revision)
                    or bar_roles_confirmed.get() is not True
                    or state.region != region or state.direction != direction):
                return
            state.clear_sample_and_calibration()
            bar_roles_confirmed.set(False)
            bar_sample_text.set("The sample and any previous calibration were cleared. Sample this frame again.")
            bar_measurement_status.set(format_bar_refusal(getattr(error, "code", None)))
            update_bar_measurement_controls()
            return
        calibration_token = state.calibration_token
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or calibration_token is None
                or state.region != region or state.direction != direction):
            return
        bar_roles_confirmed.set(False)
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or state.calibration_token is not calibration_token
                or state.region != region or state.direction != direction):
            return
        first_edge, last_edge = bar_direction_edges[direction]
        bar_sample_text.set(
            f"Confirmed roles: fill RGB {calibration.fill_rgb} at {first_edge}; "
            f"background RGB {calibration.background_rgb} at {last_edge}. "
            "Only these two RGB colors and numeric results remain in memory; no image is stored."
        )
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or state.calibration_token is not calibration_token):
            return
        token = calibration_token
        bar_measurement_status.set(format_bar_calibration_summary(
            calibration, frame_id=token.frame_id,
            captured_at_ms=token.captured_at_ms,
        ) + " Use the existing preview to obtain a newer frame, pause it, then choose Measure current paused frame.")
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or state.calibration_token is not calibration_token):
            return
        update_bar_measurement_controls()

    def measure_current_bar():
        nonlocal bar_measurement_generation
        context = current_bar_measurement_context()
        state = bar_measurement_state
        calibration = state.calibration
        calibration_token = state.calibration_token
        region, direction = state.region, state.direction
        if context is None:
            clear_bar_measurement(
                "Unknown — authorization or pause state changed. Obtain a newer authorized paused frame.",
                require_new_frame=True,
            )
            return
        if (calibration is None or calibration_token is None
                or calibration.roles_confirmed is not True
                or region is None or direction is None
                or bar_direction_tokens.get(bar_direction_var.get()) != direction
                or context[0].frame_id <= calibration_token.frame_id
                or context[0].captured_at_ms <= calibration_token.captured_at_ms):
            bar_measurement_status.set(
                "Unknown — obtain a newer authorized frame using the existing preview, pause it, then measure explicitly."
            )
            return
        bar_measurement_generation += 1
        generation = bar_measurement_generation
        bar_roles_confirmed.set(False)
        state.measurement = None
        state.measurement_token = None
        bar_measurement_status.set(
            f"Measuring only paused snapshot frame {context[0].frame_id}; no capture or AI request was made."
        )
        try:
            result = measure_bar(context[1], calibration, region, masks=context[3])
            if (not bar_operation_is_current(
                    context, generation, calibration=calibration)
                    or state.calibration_token != calibration_token
                    or state.region != region or state.direction != direction
                    or bar_direction_tokens.get(bar_direction_var.get()) != direction):
                raise RuntimeError("The bar measurement became stale")
            state.accept_measurement(result, context[0])
            summary = format_bar_measurement_summary(
                calibration, result,
                calibration_frame_id=calibration_token.frame_id,
                calibration_captured_at_ms=calibration_token.captured_at_ms,
                frame_id=context[0].frame_id,
                captured_at_ms=context[0].captured_at_ms,
            )
        except Exception as error:
            if (not bar_operation_is_current(
                    context, generation, calibration=calibration)
                    or state.calibration_token is not calibration_token
                    or state.region != region or state.direction != direction):
                return
            state.measurement = None
            state.measurement_token = None
            if getattr(error, "code", None) in {
                    "invalid_calibration", "selected_region_changed"}:
                state.clear_sample_and_calibration()
                bar_sample_text.set("The calibration was cleared. Sample and confirm the current bar again.")
            bar_measurement_status.set(format_bar_refusal(getattr(error, "code", None)))
            update_bar_measurement_controls()
            return
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or state.calibration_token is not calibration_token
                or state.measurement is not result
                or state.measurement_token != context[0]
                or state.region != region or state.direction != direction):
            return
        bar_measurement_status.set(summary)
        if (not bar_operation_is_current(
                context, generation, calibration=calibration)
                or state.calibration_token is not calibration_token
                or state.measurement is not result
                or state.measurement_token != context[0]):
            return
        update_bar_measurement_controls()

    def note_local_change_frame_arrived():
        reference = local_change_reference
        if reference is None:
            return
        if reference["scope_key"] != current_reading_scope_key():
            invalidate_local_change_comparison(
                "The authorized source changed. The saved local reference was discarded."
            )
            return
        frame_id = visual_frame_id
        captured_at_ms = visual_frame_captured_at_ms
        if (type(frame_id) is not int or frame_id <= reference["frame_id"]
                or type(captured_at_ms) is not int
                or captured_at_ms <= reference["captured_at_ms"]):
            return
        if local_change_busy:
            local_change_status.set(
                f"Comparison remains tied to its chosen frame pair; newer frame {frame_id} "
                "was not added to that comparison. Wait for its result or clear the reference."
            )
        elif local_change_result is not None:
            local_change_status.set(
                f"The visible result covers frames {local_change_result['previous_frame_id']} "
                f"and {local_change_result['current_frame_id']}. New frame {frame_id} is ready "
                "for a separate explicit comparison."
            )
        elif frame_id > reference["last_attempted_frame_id"]:
            local_change_status.set(
                f"Reference frame {reference['frame_id']} remains saved. New authorized frame "
                f"{frame_id} at +{captured_at_ms:,} ms is ready; compare explicitly."
            )
        update_local_change_controls()

    def invalidate_local_change_comparison(message):
        nonlocal local_change_reference, local_change_result, local_change_generation
        local_change_generation += 1
        previous = local_change_reference
        local_change_reference = None
        local_change_result = None
        if previous is not None:
            try:
                previous["image"].close()
            except Exception:
                pass
            clear_reading_baseline()
        local_change_status.set(message)
        set_local_change_details("")
        update_local_change_controls()

    def clear_local_change_reference():
        invalidate_local_change_comparison(
            "Local reference and comparison were cleared. No image was captured or sent.",
        )

    def save_local_change_reference():
        nonlocal local_change_reference, local_change_result, local_change_generation
        if (target is None or frame is None or visual_scope_mode != "selected_window"
                or source_rect is None or source_size is None):
            local_change_status.set(
                "Select and authorize one window, then capture a later preview frame before saving a reference."
            )
            return
        scope_key = current_reading_scope_key()
        if not local_change_scope_is_current(scope_key):
            clear("Selected-window authorization or foreground focus changed; the scope was cleared.")
            return
        frame_identity = frame
        frame_id = visual_frame_id
        captured_at_ms = visual_frame_captured_at_ms
        try:
            reference_image = apply_exclusion_masks(frame_identity, tuple(vision_masks))
        except (OSError, ValueError, RuntimeError, MemoryError):
            local_change_status.set(
                "The current authorized frame could not be retained safely; no comparison reference was saved."
            )
            return
        if (frame is not frame_identity or visual_frame_id != frame_id
                or visual_frame_captured_at_ms != captured_at_ms
                or current_reading_scope_key() != scope_key
                or not local_change_scope_is_current(scope_key)):
            reference_image.close()
            if target is not None and not foreground_scope_is_current(api, target):
                clear("Selected-window authorization or foreground focus changed; the scope was cleared.")
            else:
                local_change_status.set(
                    "The preview changed while saving. No reference was retained; review the latest frame."
                )
            return
        previous = local_change_reference
        clear_reading_baseline()
        if previous is not None:
            previous["image"].close()
        local_change_generation += 1
        local_change_reference = {
            "image": reference_image,
            "scope_key": scope_key,
            "frame_id": frame_id,
            "captured_at_ms": captured_at_ms,
            "last_attempted_frame_id": frame_id,
        }
        local_change_result = None
        set_local_change_details("")
        local_change_status.set(
            f"Reference saved from authorized frame {frame_id} at +{captured_at_ms:,} ms. "
            "Wait for a distinct later frame, then compare explicitly."
        )
        update_local_change_controls()

    def poll_local_change_result(ticket):
        nonlocal local_change_busy, local_change_job_ticket, local_change_poll_after
        nonlocal local_change_result
        if ticket != local_change_job_ticket:
            return
        local_change_poll_after = None
        try:
            entry = local_change_results.get_nowait()
        except Empty:
            if local_change_busy:
                try:
                    local_change_poll_after = root.after(
                        40, lambda: poll_local_change_result(ticket),
                    )
                except Exception:
                    local_change_busy = False
                    local_change_job_ticket = None
                    local_change_result = None
                    set_local_change_details("")
                    while True:
                        try:
                            local_change_results.get_nowait()
                        except Empty:
                            break
                    local_change_status.set(
                        "The comparison result could not be delivered to the window. "
                        "No result was kept. Keep the reference and wait for a later frame to retry, "
                        "or clear it."
                    )
                    update_local_change_controls()
            return
        local_change_busy = False
        local_change_job_ticket = None
        try:
            (result_ticket, scope_key, previous_frame_id, current_frame_id,
             previous_captured_at_ms, current_captured_at_ms, summary, error_type) = entry
        except (TypeError, ValueError):
            local_change_status.set("The local comparison result was invalid and was discarded.")
            update_local_change_controls()
            return
        if (result_ticket != ticket or ticket[0] != local_change_generation
                or local_change_reference is None
                or local_change_reference["scope_key"] != scope_key):
            update_local_change_controls()
            return
        if not local_change_scope_is_current(scope_key, allow_ai_page=True):
            if target is not None and not foreground_scope_is_current(api, target):
                clear("Selected-window authorization or foreground focus changed; the scope was cleared.")
            else:
                invalidate_local_change_comparison(
                    "The authorized source changed before comparison completed; the result was discarded."
                )
            return
        if error_type is not None or summary is None:
            local_change_status.set(
                "Local comparison failed safely. No frame result was kept; wait for a new captured frame before retrying."
            )
            update_local_change_controls()
            return
        try:
            formatted = format_local_frame_comparison(
                summary,
                previous_frame_id=previous_frame_id,
                current_frame_id=current_frame_id,
                previous_captured_at_ms=previous_captured_at_ms,
                current_captured_at_ms=current_captured_at_ms,
            )
        except ValueError:
            local_change_status.set(
                "The frame order could not be verified; comparison details were discarded."
            )
            update_local_change_controls()
            return
        lines = formatted.splitlines()
        local_change_result = {
            "scope_key": scope_key,
            "previous_frame_id": previous_frame_id,
            "current_frame_id": current_frame_id,
            "summary": summary,
        }
        local_change_status.set(lines[0])
        set_local_change_details("\n".join(lines[1:]))
        update_local_change_controls()

    def compare_local_change_reference():
        nonlocal local_change_busy, local_change_job_ticket, local_change_poll_after
        nonlocal local_change_request_serial
        reference = local_change_reference
        if reference is None:
            local_change_status.set("Save one authorized frame as the local reference first.")
            return
        scope_key = reference["scope_key"]
        if not local_change_scope_is_current(scope_key):
            if target is not None and not foreground_scope_is_current(api, target):
                clear("Selected-window authorization or foreground focus changed; the scope was cleared.")
            else:
                invalidate_local_change_comparison(
                    "The current scope differs from the saved reference. Save a new reference for this scope."
                )
            return
        current_frame_id = visual_frame_id
        current_captured_at_ms = visual_frame_captured_at_ms
        try:
            _validate_local_frame_pair_order(
                reference["frame_id"], current_frame_id,
                reference["captured_at_ms"], current_captured_at_ms,
            )
        except ValueError:
            local_change_status.set(
                "A distinct later captured frame is required. No new frame was captured."
            )
            update_local_change_controls()
            return
        if (current_frame_id <= reference["last_attempted_frame_id"]
                or local_change_busy or not local_change_worker_slot.acquire(blocking=False)):
            local_change_status.set(
                "This frame was already used or a comparison is still running. Wait for a new frame."
            )
            update_local_change_controls()
            return
        while True:
            try:
                local_change_results.get_nowait()
            except Empty:
                break
        frame_identity = frame
        try:
            previous_image = reference["image"].copy()
            current_image = frame_identity.copy()
        except Exception:
            local_change_worker_slot.release()
            local_change_status.set(
                "The authorized frames could not be copied for local comparison. No result was produced."
            )
            return
        masks = tuple(vision_masks)
        if (not local_change_scope_is_current(scope_key)
                or frame is not frame_identity
                or visual_frame_id != current_frame_id
                or visual_frame_captured_at_ms != current_captured_at_ms):
            previous_image.close()
            current_image.close()
            local_change_worker_slot.release()
            local_change_status.set(
                "The selected source changed before comparison started. No comparison was run."
            )
            return
        reference["last_attempted_frame_id"] = current_frame_id
        local_change_request_serial += 1
        ticket = (local_change_generation, local_change_request_serial)
        local_change_busy = True
        local_change_job_ticket = ticket
        local_change_result = None
        set_local_change_details("")
        local_change_status.set(
            f"Comparing frames {reference['frame_id']} and {current_frame_id} locally. "
            "No image is sent or retained by the comparison worker."
        )
        update_local_change_controls()

        def work():
            summary = None
            error_type = None
            try:
                summary = summarize_frame_changes(
                    previous_image, current_image, masks=masks,
                )
            except Exception as error:
                error_type = type(error).__name__
            finally:
                previous_image.close()
                current_image.close()
            entry = (
                ticket, scope_key, reference["frame_id"], current_frame_id,
                reference["captured_at_ms"], current_captured_at_ms,
                summary, error_type,
            )
            try:
                local_change_results.put_nowait(entry)
            except Exception:
                try:
                    local_change_results.get_nowait()
                except Empty:
                    pass
                try:
                    local_change_results.put_nowait(entry)
                except Exception:
                    pass
            finally:
                local_change_worker_slot.release()

        try:
            local_change_poll_after = root.after(
                40, lambda: poll_local_change_result(ticket),
            )
            worker = Thread(target=work, name="local-frame-comparison", daemon=True)
            worker.start()
        except Exception:
            if local_change_poll_after is not None:
                try:
                    root.after_cancel(local_change_poll_after)
                except Exception:
                    pass
                local_change_poll_after = None
            previous_image.close()
            current_image.close()
            local_change_worker_slot.release()
            local_change_busy = False
            local_change_job_ticket = None
            local_change_status.set(
                "Local comparison could not start safely. No image was sent or result applied."
            )
            update_local_change_controls()

    def toggle_local_change_details():
        if local_change_result is None:
            return
        if local_change_details_frame.winfo_manager():
            local_change_details_frame.pack_forget()
        else:
            local_change_details_frame.pack(fill="both", expand=True, pady=(4, 0))
        update_local_change_controls()

    def draw_frame_search_result():
        outcome = frame_search_outcome
        expected = frame_search_snapshot
        if (expected is None or outcome is None or outcome.region is None
                or outcome.status not in ("supported", "unchanged")):
            return False
        try:
            current, project, model, _label_text, display_label = (
                _frame_search_live_binding(expected)
            )
            if (current != expected or frame is not frame_search_frame
                    or project is not frame_search_project or model is not frame_search_model
                    or display_label != frame_search_label or photo is None):
                raise PermissionError("The displayed frame search result is stale")
            displayed_rect = (0, 0, photo.width(), photo.height())
            projected = frame_search_ui.project_half_open_rect(
                outcome.region, expected.frame_size, displayed_rect,
            )
            canvas.create_rectangle(
                *projected, outline="#FFE28A", width=3,
                tags=("frame-search-result",),
            )
            return True
        except Exception:
            clear_frame_search(
                "Search result cleared because the frame or selection is no longer current."
            )
            return False

    def show():
        nonlocal photo
        canvas.update_idletasks()
        display_size = (max(320, canvas.winfo_width() - 8), max(180, canvas.winfo_height() - 8))
        canvas.delete("all")
        with frame.copy() as small:
            small.thumbnail(display_size, Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(small)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        scale_x = photo.width() / frame.width
        scale_y = photo.height() / frame.height
        for left, top, right, bottom in vision_masks:
            canvas.create_rectangle(
                left * scale_x, top * scale_y, right * scale_x, bottom * scale_y,
                fill="#000000", outline="#FF756C", width=2,
            )
        selected_region = visual_project.region_selection
        if selected_region is not None:
            left, top, right, bottom = selected_region.bounds
            canvas.create_rectangle(
                left * scale_x, top * scale_y, right * scale_x, bottom * scale_y,
                outline="#87F4EF", width=2, dash=(5, 3), tags="visual-region",
            )
        max_x = max(0, frame.width - ANALYSIS_SIZE[0])
        max_y = max(0, frame.height - ANALYSIS_SIZE[1])
        enabled = frame.width >= ANALYSIS_SIZE[0] and frame.height >= ANALYSIS_SIZE[1]
        offset_x_box.configure(to=max_x, state="normal" if enabled else "disabled")
        offset_y_box.configure(to=max_y, state="normal" if enabled else "disabled")
        try:
            if int(offset_x.get()) > max_x:
                offset_x.set(str(max_x))
            if int(offset_y.get()) > max_y:
                offset_y.set(str(max_y))
        except ValueError:
            offset_x.set("0")
            offset_y.set("0")
        update_ai_buttons()
        update_local_change_controls()
        sync_bar_measurement_frame()
        draw_frame_search_result()

    def allow():
        nonlocal frame, target, source_label, source_rect, source_size, frame_timestamp
        nonlocal visual_scope_generation, visual_scope_mode, visual_frame_id
        nonlocal visual_scope_display_geometry
        nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
        nonlocal visual_frame_captured_at_monotonic
        clear()
        index = picker.current()
        if not 0 <= index < len(items):
            status.set("Select a window first.")
            return
        try:
            target = items[index]
            captured_at = []
            frame = snapshot(api, target, on_captured=lambda: captured_at.append(monotonic()))
            if len(captured_at) != 1:
                frame.close()
                frame = None
                raise RuntimeError("The authorized frame capture time could not be verified")
            frame_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            source_label = f"Window {target.title!r}, PID {target.pid}, client area"
            source_rect = (0, 0, target.size[0], target.size[1])
            source_size = target.size
            clear_scene_history()
            visual_scope_generation += 1
            visual_scope_mode = "selected_window"
            visual_scope_time_origin = captured_at[0]
            visual_frame_id += 1
            visual_frame_captured_at_ms = 0
            visual_frame_captured_at_monotonic = captured_at[0]
            show()
            status.set("Window authorized. Start preview for continuous observation, or select a crop for analysis.")
            update_monitor_buttons()
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            clear(str(error))

    def retained_scope_snapshot():
        return (
            frame, target, source_label,
            tuple(source_rect) if source_rect is not None else None,
            tuple(source_size) if source_size is not None else None,
            tuple(vision_masks), visual_scope_generation, visual_frame_id,
            visual_frame_captured_at_ms, visual_scope_mode,
            visual_scope_display_geometry, frame_timestamp,
        )

    def retained_scope_snapshot_is_current(expected):
        if type(expected) is not tuple or len(expected) != 12:
            return False
        current = retained_scope_snapshot()
        return (
            expected[0] is current[0]
            and expected[1] is current[1]
            and expected[2:10] == current[2:10]
            and expected[11] == current[11]
            and expected[10] is current[10]
        )

    def retained_scope_source_is_current():
        if (active_page != "monitor" or frame is None or source_rect is None
                or source_size is None or visual_scope_mode not in (
                    "selected_window", "one_shot_region")):
            return False
        return _current_visual_source_is_current(target, source_label)

    def retained_scope_reauthorization_message():
        if target is None:
            return (
                "The primary display or DPI could not be verified. Move ShadowPlayer to the primary display, "
                "then select and authorize the region again."
            )
        return "The authorized window changed. Select and authorize it again."

    def clear_narrowed_scope_safely(message, owned_frame, expected_generation):
        nonlocal target, frame, photo, start, source_label, source_rect, source_size
        nonlocal crop_mode, mask_mode, frame_timestamp, visual_scope_generation
        nonlocal visual_scope_mode, visual_region_mode, visual_scope_display_geometry
        nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
        nonlocal visual_frame_captured_at_monotonic, visual_keyboard_focus
        nonlocal narrow_gesture_snapshot, fixed_crop_snapshot
        try:
            clear(message)
            return True
        except Exception:
            if (frame is not owned_frame
                    or visual_scope_generation not in (
                        expected_generation, expected_generation + 1,
                    )):
                return False
            for cleanup in (
                lambda: stop_active_practice("page", close_window=True),
                lambda: clear_bar_measurement(
                    "Selected source authorization was cleared after a cleanup error.",
                    require_new_frame=True,
                ),
                lambda: invalidate_local_change_comparison(
                    "The selected source authorization was cleared after a cleanup error."
                ),
                cancel_pending_region_selection,
                lambda: invalidate_screen_review(
                    "The source or page changed. Select current visual projects and review bounds again.",
                    clear_selection=True,
                    clear_history=True,
                ),
                lambda: stop_visual_teaching(clear_all_projects=True),
                stop_monitoring,
                clear_reading_baseline,
                invalidate_analysis,
            ):
                try:
                    cleanup()
                except Exception:
                    pass
            try:
                if owned_frame is not None:
                    entry = region_delivery_images.get(id(owned_frame))
                    if entry is not None and entry[0] is owned_frame:
                        close_region_delivery_image(owned_frame)
                    else:
                        owned_frame.close()
            except Exception:
                pass
            vision_masks.clear()
            target = frame = photo = start = None
            source_label = source_rect = source_size = None
            crop_mode = mask_mode = visual_region_mode = False
            frame_timestamp = None
            visual_scope_display_geometry = None
            narrow_gesture_snapshot = fixed_crop_snapshot = None
            clear_scene_history()
            visual_scope_generation += 1
            visual_scope_mode = None
            visual_scope_time_origin = None
            visual_frame_captured_at_ms = None
            visual_frame_captured_at_monotonic = None
            visual_keyboard_focus = False
            try:
                status.set("The selected scope was cleared safely after a display cleanup error.")
                update_monitor_buttons()
            except Exception:
                pass
            return False

    def commit_narrowed_scope(area, expected_snapshot):
        nonlocal frame, photo, source_rect, crop_mode, mask_mode, visual_region_mode
        nonlocal start, visual_scope_generation, narrow_gesture_snapshot, fixed_crop_snapshot
        if (type(expected_snapshot) is not tuple or len(expected_snapshot) != 12
                or not retained_scope_snapshot_is_current(expected_snapshot)):
            return False
        if not retained_scope_source_is_current():
            clear_narrowed_scope_safely(
                retained_scope_reauthorization_message(), expected_snapshot[0], expected_snapshot[6],
            )
            return False
        if preview_running:
            pause_monitoring()
        if not retained_scope_snapshot_is_current(expected_snapshot):
            return False
        if not retained_scope_source_is_current():
            clear_narrowed_scope_safely(
                retained_scope_reauthorization_message(), expected_snapshot[0], expected_snapshot[6],
            )
            return False
        previous = None
        try:
            child, child_rect, child_masks, visible_pixels = narrow_retained_scope_frame(
                frame, source_rect, tuple(vision_masks), area,
            )
        except (OSError, ValueError, TypeError, MemoryError) as error:
            status.set("The new area could not be verified. The retained frame is unchanged. " + str(error))
            return False
        if (not retained_scope_source_is_current()
                or not retained_scope_snapshot_is_current(expected_snapshot)):
            child.close()
            if not retained_scope_source_is_current():
                clear_narrowed_scope_safely(
                    retained_scope_reauthorization_message(), expected_snapshot[0], expected_snapshot[6],
                )
            else:
                status.set("The retained frame changed during selection. Choose an area again.")
            return False
        try:
            invalidate_analysis()
            invalidate_local_change_comparison(
                "The retained area changed. A new local reference is required."
            )
            clear_bar_measurement(
                "The retained area changed. Bar samples and calibration were cleared.",
                require_new_frame=True,
            )
            if stop_visual_teaching(
                    "The retained area changed. Stored examples were kept and visual teaching permission was cleared.",
                    clear_all_projects=True) is not True:
                raise RuntimeError("Visual teaching permission could not be cleared safely")
            clear_reading_baseline()
            invalidate_screen_review(
                "The retained area changed. Screen review results and prior frames were cleared.",
                clear_selection=True,
                clear_history=True,
            )
            if (not retained_scope_source_is_current()
                    or not retained_scope_snapshot_is_current(expected_snapshot)):
                child.close()
                if not retained_scope_source_is_current():
                    clear_narrowed_scope_safely(
                        retained_scope_reauthorization_message(), expected_snapshot[0], expected_snapshot[6],
                    )
                else:
                    status.set("The retained frame changed during selection. Choose an area again.")
                return False
            previous = frame
            frame = child
            source_rect = child_rect
            vision_masks[:] = child_masks
            clear_scene_history()
            visual_scope_generation += 1
            crop_mode = False
            mask_mode = False
            visual_region_mode = False
            narrow_gesture_snapshot = None
            fixed_crop_snapshot = None
            start = None
            canvas.delete("outline")
            show()
            committed_snapshot = retained_scope_snapshot()
            if (frame is not child
                    or not retained_scope_source_is_current()
                    or not retained_scope_snapshot_is_current(committed_snapshot)):
                raise RuntimeError("The narrowed scope changed while it was being displayed")
            if previous is not None:
                entry = region_delivery_images.get(id(previous))
                if entry is not None and entry[0] is previous:
                    close_region_delivery_image(previous)
                else:
                    previous.close()
            status.set(
                f"Retained source pixels {source_rect}. {len(child_masks)} inherited black mask(s) remain opaque. "
                f"{visible_pixels} pixels remain visible. No new image was captured."
            )
            return True
        except Exception:
            staged_scope_is_owned = (
                frame is child and target is expected_snapshot[1]
                and source_label == expected_snapshot[2]
                and source_rect == child_rect and source_size == expected_snapshot[4]
                and tuple(vision_masks) == child_masks
                and visual_scope_generation == expected_snapshot[6] + 1
                and visual_frame_id == expected_snapshot[7]
                and visual_scope_mode == expected_snapshot[9]
                and visual_scope_display_geometry is expected_snapshot[10]
                and frame_timestamp == expected_snapshot[11]
            )
            previous_scope_is_unchanged = (
                frame is expected_snapshot[0]
                and retained_scope_snapshot_is_current(expected_snapshot)
            )
            try:
                if frame is not child or staged_scope_is_owned:
                    child.close()
            except Exception:
                pass
            if previous is not None and previous is not frame:
                try:
                    previous.close()
                except Exception:
                    pass
            if staged_scope_is_owned or previous_scope_is_unchanged:
                owned_frame = child if staged_scope_is_owned else expected_snapshot[0]
                clear_narrowed_scope_safely(
                    "The retained area could not be updated safely. The authorized scope was cleared.",
                    owned_frame, expected_snapshot[6],
                )
            else:
                try:
                    status.set("The retained scope changed during display. A newer selection was left untouched.")
                except Exception:
                    pass
            return False

    def select_crop_at(origin, expected_snapshot):
        if (type(expected_snapshot) is not tuple or len(expected_snapshot) != 12
                or not retained_scope_snapshot_is_current(expected_snapshot)):
            return False
        if frame is None or source_rect is None:
            status.set("Retain an authorized preview before selecting a smaller area.")
            return False
        if (type(origin) not in (tuple, list) or len(origin) != 2
                or any(type(value) is not int for value in origin)):
            status.set("Crop offsets must be nonnegative integers.")
            return False
        x, y = origin
        if not (0 <= x <= frame.width - ANALYSIS_SIZE[0]
                and 0 <= y <= frame.height - ANALYSIS_SIZE[1]):
            status.set("The full 480x300 crop must fit inside the retained frame.")
            return False
        return commit_narrowed_scope(
            (x, y, x + ANALYSIS_SIZE[0], y + ANALYSIS_SIZE[1]), expected_snapshot,
        )

    def begin(event):
        nonlocal start, crop_mode
        nonlocal narrow_gesture_snapshot
        nonlocal bar_selection_start, bar_selection_snapshot, bar_selection_generation
        nonlocal bar_selection_masks
        if frame is None or photo is None or not (0 <= event.x < photo.width() and 0 <= event.y < photo.height()):
            return
        if bar_measurement_mode:
            context = current_bar_measurement_context(allow_bar_gesture=True)
            if context is None:
                clear_bar_measurement(
                    "Unknown — the paused selected-window frame changed. Clear and re-authorize before drawing.",
                    require_new_frame=True,
                )
                return
            bar_selection_start = event.x, event.y
            bar_selection_snapshot = context[0]
            bar_selection_generation = bar_measurement_generation
            bar_selection_masks = context[3]
            canvas.focus_set()
            return
        if visual_region_mode:
            if not _visual_scope_or_clear(require_region=False):
                return
            canvas.focus_set()
            start = event.x, event.y
            return
        if crop_mode:
            if (type(fixed_crop_snapshot) is not tuple
                    or len(fixed_crop_snapshot) != 12
                    or not retained_scope_snapshot_is_current(fixed_crop_snapshot)):
                return
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                offset_x.set(str(origin[0]))
                offset_y.set(str(origin[1]))
                select_crop_at(origin, fixed_crop_snapshot)
            except (OSError, ValueError, MemoryError) as error:
                status.set(str(error) + " Click another upper-left point or clear the preview.")
            return
        if preview_running:
            pause_monitoring()
        invalidate_analysis()
        narrow_gesture_snapshot = (
            retained_scope_snapshot() if not mask_mode else None
        )
        start = event.x, event.y

    def drag(event):
        if bar_measurement_mode and bar_selection_start is not None:
            canvas.delete("bar-outline")
            canvas.create_rectangle(
                *bar_selection_start, event.x, event.y,
                outline="#E7BD70", width=2, tags="bar-outline",
            )
            return
        if crop_mode and frame is not None and photo is not None:
            canvas.delete("outline")
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                valid = (origin[0] + ANALYSIS_SIZE[0] <= frame.width
                         and origin[1] + ANALYSIS_SIZE[1] <= frame.height)
                color = "#87f4ef" if valid else "#ff756c"
                width = ANALYSIS_SIZE[0] * photo.width() / frame.width
                height = ANALYSIS_SIZE[1] * photo.height() / frame.height
                canvas.create_rectangle(event.x, event.y, event.x + width, event.y + height,
                                        outline=color, width=2, tags="outline")
            except ValueError:
                pass
            return
        if start:
            canvas.delete("outline")
            outline = "#FF756C" if mask_mode else "#87f4ef"
            canvas.create_rectangle(*start, event.x, event.y, outline=outline, width=2, tags="outline")

    def finish(event):
        nonlocal frame, start, source_rect, mask_mode
        nonlocal narrow_gesture_snapshot, fixed_crop_snapshot
        nonlocal bar_measurement_mode, bar_selection_start
        nonlocal bar_selection_snapshot, bar_selection_generation, bar_selection_masks
        nonlocal visual_region_mode, visual_region_frame_id, visual_region_generation
        nonlocal visual_scope_generation
        nonlocal visual_scope_mode
        if bar_measurement_mode:
            first = bar_selection_start
            expected_token = bar_selection_snapshot
            expected_masks = bar_selection_masks
            generation = bar_selection_generation
            bar_selection_start = None
            bar_selection_snapshot = None
            bar_selection_generation = None
            bar_selection_masks = ()
            canvas.delete("bar-outline")
            if first is not None and generation is not None:
                finish_bar_measurement_selection(
                    first, (event.x, event.y), expected_token,
                    expected_masks, generation,
                )
            else:
                bar_measurement_mode = False
                update_bar_measurement_controls()
            return
        if not start:
            return
        selecting_visual_region = visual_region_mode
        expected_narrow_snapshot = narrow_gesture_snapshot
        if fixed_crop_snapshot is not None and crop_mode:
            expected_narrow_snapshot = fixed_crop_snapshot
        if (not selecting_visual_region and not mask_mode
                and (type(expected_narrow_snapshot) is not tuple
                     or len(expected_narrow_snapshot) != 12
                     or not retained_scope_snapshot_is_current(expected_narrow_snapshot))):
            return
        narrow_gesture_snapshot = None
        first, start = start, None
        canvas.delete("outline")
        try:
            if visual_region_mode:
                visual_region_mode = False
                if not _visual_scope_or_clear(require_region=False):
                    return
                area = selection(
                    first, (event.x, event.y),
                    (photo.width(), photo.height()), frame.size,
                )
                visual_selection = visual_project.select_region(
                    frame.size, area, tuple(vision_masks),
                )
                visual_region_frame_id = visual_frame_id
                visual_region_generation = visual_scope_generation
                visual_region_status.set(
                    f"Visible region {visual_selection.bounds} · normalized {visual_selection.normalized_region} · "
                    f"{'one-shot image' if visual_scope_mode == 'one_shot_region' else 'selected-window frames'}."
                )
                clear_visual_prediction("Unknown — preview a label or add confirmed examples for this region.")
                show()
                status.set("Visual region selected from the already retained, masked image. Grant teaching consent separately.")
                return
            if target is not None and not target_identity_matches(
                    api, target, api.identify(target.handle)):
                clear("Window changed. Select it again.")
                return
            mapper = selection_outward if mask_mode else selection
            area = mapper(first, (event.x, event.y), (photo.width(), photo.height()), frame.size)
            if mask_mode:
                if len(vision_masks) >= 64:
                    raise ValueError("No more than 64 exclusion masks can be applied to one selected image")
                invalidate_local_change_comparison(
                    "The exclusion masks changed. Save a new local reference after reviewing this scope."
                )
                stop_visual_teaching("An exclusion mask changed the visible pixels. Select the visual region and consent again.")
                masked = apply_exclusion_masks(frame, (area,))
                previous = frame
                frame = masked
                previous.close()
                vision_masks.append(area)
                clear_scene_history()
                if target is not None:
                    visual_scope_generation += 1
                invalidate_screen_review(
                    "An exclusion mask changed. Select projects and review the masked frame again.",
                    clear_selection=False,
                )
                mask_mode = False
                vision_scope_reviewed.set(False)
                clear_reading_baseline()
                show()
                status.set(
                    f"Black exclusion mask {len(vision_masks)} applied to this selected image. "
                    "Review the black overlay, then separately confirm each vision request."
                )
                return
            commit_narrowed_scope(area, expected_narrow_snapshot)
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            if selecting_visual_region:
                stop_visual_teaching(
                    "Region selection failed; the previous selection and consent were revoked."
                )
                status.set(
                    "No visual region is selected. Review the image and choose a smaller unmasked region. "
                    + str(error)
                )
            else:
                status.set(str(error))

    def select_fixed_crop():
        nonlocal crop_mode, mask_mode, start, visual_region_mode
        nonlocal narrow_gesture_snapshot, fixed_crop_snapshot
        cancel_bar_measurement_gesture()
        if preview_running:
            pause_monitoring()
        if frame is None or photo is None:
            status.set("Retain a preview before selecting a crop.")
            return
        if frame.width < ANALYSIS_SIZE[0] or frame.height < ANALYSIS_SIZE[1]:
            status.set("The retained preview is smaller than 480x300 pixels.")
            return
        stop_visual_teaching("The crop selection changed. Select the visual region and consent again.")
        visual_region_mode = False
        invalidate_analysis()
        start = None
        narrow_gesture_snapshot = None
        fixed_crop_snapshot = retained_scope_snapshot()
        crop_mode = True
        mask_mode = False
        canvas.delete("outline")
        status.set(
            "Click the 480x300 box's upper-left corner, or enter exact x/y offsets below. "
            "Inherited black masks stay black and are clipped to the smaller area."
        )

    def select_crop_offsets():
        if (not crop_mode or type(fixed_crop_snapshot) is not tuple
                or len(fixed_crop_snapshot) != 12
                or not retained_scope_snapshot_is_current(fixed_crop_snapshot)):
            return False
        try:
            if not offset_x.get().isdigit() or not offset_y.get().isdigit():
                raise ValueError("Crop offsets must be nonnegative integers")
            return select_crop_at(
                (int(offset_x.get()), int(offset_y.get())),
                fixed_crop_snapshot,
            )
        except ValueError as error:
            status.set(str(error))
            return False

    def begin_mask_selection():
        nonlocal mask_mode, crop_mode, start, visual_region_mode
        nonlocal narrow_gesture_snapshot, fixed_crop_snapshot
        cancel_bar_measurement_gesture()
        if preview_running:
            pause_monitoring()
        if frame is None or photo is None:
            status.set("Retain and select a local image region before adding an exclusion mask.")
            return
        stop_visual_teaching("Mask selection started. Select the visual region and consent again after applying it.")
        visual_region_mode = False
        invalidate_analysis()
        crop_mode = False
        mask_mode = True
        start = None
        narrow_gesture_snapshot = None
        fixed_crop_snapshot = None
        canvas.delete("outline")
        status.set("Drag over sensitive content to black it out before local analysis or vision. Masks are shown in black.")

    def clear_exclusion_masks():
        if not vision_masks:
            status.set("There are no exclusion masks to clear.")
            return
        clear("Masked pixels cannot be recovered from this retained image. Re-select the source for a new unmasked capture.")

    def analyze():
        if preview_running:
            pause_monitoring()
        if frame is None or source_rect is None or source_size is None or source_label is None:
            invalidate_analysis()
            status.set("Retain a preview and select a crop first.")
            return
        try:
            analyzed_frame = apply_exclusion_masks(frame, vision_masks)
            try:
                analysis_model = selected_imitation_policy()
                selected_ready = bool(getattr(analysis_model, "ready", False))
                result = session.analyze(
                    analyzed_frame, api, target, source_label, source_rect, source_size,
                    model=analysis_model if selected_ready else None,
                    model_source=model_source if selected_ready else None,
                )
            finally:
                analyzed_frame.close()
            text = format_analysis(result)
            if imitation_strategy.get() == "Temporal" and temporal_policy is None:
                text += "\nTemporal remains selected but unavailable; no other model was used."
            analysis_text.set(text)
            status.set("Analysis used the retained image only; no game input was sent.")
        except (OSError, ValueError, MemoryError) as error:
            analysis_text.set("")
            if target is not None and "Window changed" in str(error):
                clear("Window changed. Select it again.")
            else:
                session.result = None
                status.set(str(error))

    def load_model(selected_path=None):
        if not prepare_learning_file_dialog():
            return
        base = learning_replacement_snapshot()
        path = selected_path or filedialog.askopenfilename(
            parent=root, title="Load local learning ZIP",
            filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
        )
        if not path:
            status.set(
                "Learning ZIP load cancelled; current models and examples were kept. "
                "The source frame remains, but visual region selection and teaching consent were cleared. "
                "Preview remains paused; select and authorize the region again to teach."
            )
            return
        try:
            if learning_replacement_snapshot()[:2] != base[:2]:
                status.set("The learning data changed while choosing a file. Open it again.")
                return
            candidate = load_local_learning_package(path)
            if learning_replacement_snapshot()[:2] != base[:2]:
                status.set("The learning data changed while reading the file. Open it again.")
                return
            apply_learning_candidate(candidate, path)
        except (OSError, ValueError, TypeError, MemoryError, RuntimeError):
            status.set(
                "Local learning ZIP was rejected; current models and examples remain unchanged. "
                "The source frame remains, but visual region selection and teaching consent were cleared. "
                "Preview remains paused and is not resumed automatically."
            )
        update_ai_buttons()

    def configure_ai():
        nonlocal ai_config, ai_local_model_proof
        existing = ai_config_dialog[0]
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.lift()
                    existing.focus_set()
                    return
            except tk.TclError:
                pass
        dialog = tk.Toplevel(root)
        ai_config_dialog[0] = dialog
        dialog.title("Configure AI provider")
        dialog.transient(root)
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        ttk.Label(
            panel,
            text=(
                "Text is the default and sends numeric observations only. Vision requires an explicit "
                "per-request review. DeepSeek vision is available only for the exact model name "
                "deepseek-flash after you select Vision. A local endpoint can still forward data, "
                "which this app cannot verify. Changing the model or provider clears the session key "
                "and revokes the previous configuration. Re-enter the cloud key and choose Keep in memory. "
                "Cancelling edits does not restore the previous configuration. When returning to Custom, "
                "check the connection mode and endpoint."
            ),
            wraplength=540,
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        initial_provider = ai_config.provider if ai_config else ai_provider_selection[0]
        provider = tk.StringVar(value=PROVIDER_LABELS[initial_provider])
        provider_ids = {label: key for key, label in PROVIDER_LABELS.items()}

        def selected_provider():
            return provider_ids.get(provider.get(), "")

        default_mode, default_endpoint = provider_defaults(initial_provider)
        mode = tk.StringVar(value=ai_config.mode if ai_config else default_mode)
        endpoint = tk.StringVar(value=ai_config.endpoint if ai_config else default_endpoint)
        model_drafts = dict(ai_model_selections)
        cleared_drafts = set()
        initial_model = model_drafts.setdefault(initial_provider, default_model_selection(initial_provider))
        model_name = tk.StringVar(value=model_selection_display(initial_provider, initial_model))
        model_help = tk.StringVar()
        local_model_choice = tk.StringVar(value="")
        local_model_status = tk.StringVar(
            value="Use List installed local models to check this Ollama local endpoint."
        )
        local_model_candidates = [()]
        local_model_proof = [None]
        local_lookup_serial = [0]
        local_lookup_cancel = [None]
        local_lookup_busy = [False]
        local_lookup_queue = [None]
        local_lookup_thread = [None]
        local_lookup_after = [None]
        local_model_choice_trace = [None]
        suppress_local_choice_trace = [False]
        applying_local_model = [False]
        api_key = tk.StringVar(value=ai_config.api_key if ai_config else "")
        modality = tk.StringVar(value=ai_config.modality if ai_config else "text")
        current_proof = ai_local_model_proof
        if (isinstance(current_proof, VerifiedLocalModel) and ai_config is not None
                and ai_config.provider == "ollama_local"
                and current_proof.endpoint == endpoint.get()
                and current_proof.identity.name == model_selection_value("ollama_local", model_name.get())
                and current_proof.modality == modality.get()):
            local_model_proof[0] = current_proof
            local_model_status.set(
                "The selected local model was checked in this session. Each request checks it again before sending."
            )
        ttk.Label(panel, text="Provider").grid(row=1, column=0, sticky="w", pady=(8, 2))
        provider_box = ttk.Combobox(
            panel, textvariable=provider, values=tuple(PROVIDER_LABELS.values()),
            state="readonly", width=48,
        )
        provider_box.grid(row=1, column=1, sticky="ew", pady=(8, 2))
        ttk.Label(panel, text="Connection mode").grid(row=2, column=0, sticky="w", pady=2)
        mode_box = ttk.Combobox(panel, textvariable=mode, values=("local", "cloud"), state="readonly", width=48)
        mode_box.grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Request mode").grid(row=3, column=0, sticky="w", pady=2)
        modality_box = ttk.Combobox(
            panel, textvariable=modality, values=("text", "vision"), state="readonly", width=48,
        )
        modality_box.grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Endpoint").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Entry(panel, textvariable=endpoint, width=52).grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Model").grid(row=5, column=0, sticky="w", pady=2)
        model_panel = ttk.Frame(panel)
        model_panel.grid(row=5, column=1, sticky="ew", pady=2)
        model_panel.columnconfigure(0, weight=1)
        model_box = ttk.Combobox(model_panel, textvariable=model_name, width=38)
        model_box.grid(row=0, column=0, sticky="ew")
        def clear_model():
            if dialog_is_current():
                cleared_drafts.add(last_provider[0])
                model_name.set("")

        ttk.Button(model_panel, text="Clear model", command=clear_model).grid(
            row=0, column=1, padx=(6, 0),
        )
        ttk.Label(model_panel, textvariable=model_help, wraplength=390).grid(
            row=1, column=0, columnspan=2, sticky="w",
        )
        ttk.Label(model_panel, textvariable=local_model_status, wraplength=390).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(3, 1),
        )
        local_model_box = ttk.Combobox(
            model_panel, textvariable=local_model_choice, values=(),
            state="disabled", width=38,
        )
        local_model_box.grid(row=3, column=0, sticky="ew", pady=2)
        local_model_actions = ttk.Frame(model_panel)
        local_model_actions.grid(row=3, column=1, sticky="e", padx=(6, 0), pady=2)
        local_list_button = ttk.Button(
            local_model_actions, text="List installed local models",
            command=lambda: list_installed_local_models(),
        )
        local_list_button.pack(side="top", fill="x")
        local_verify_button = ttk.Button(
            local_model_actions, text="Verify typed model",
            command=lambda: verify_typed_local_model(),
        )
        local_verify_button.pack(side="top", fill="x", pady=(3, 0))
        local_use_button = ttk.Button(
            local_model_actions, text="Use selected local model",
            command=lambda: use_selected_local_model(),
        )
        local_use_button.pack(side="top", fill="x", pady=(3, 0))
        ttk.Label(panel, text="API key (session only)").grid(row=6, column=0, sticky="w", pady=2)
        key_entry = ttk.Entry(panel, textvariable=api_key, show="•")
        key_entry.grid(row=6, column=1, sticky="ew", pady=2)
        panel.columnconfigure(1, weight=1)
        last_provider = [initial_provider]
        last_mode = [mode.get()]
        last_modality = [modality.get()]
        last_endpoint = [endpoint.get()]
        last_model = [model_name.get()]
        last_api_key = [api_key.get()]
        suppress_config_traces = [False]

        def dialog_is_current():
            if ai_config_dialog[0] is not dialog:
                return False
            try:
                return bool(dialog.winfo_exists())
            except tk.TclError:
                return False

        def local_lookup_snapshot():
            return (
                selected_provider(), mode.get(), endpoint.get(), modality.get(),
                model_name.get(), local_model_choice.get(),
            )

        def invalidate_local_lookup(*, clear_candidates=True, clear_choice=True):
            local_lookup_serial[0] += 1
            cancel_event = local_lookup_cancel[0]
            if cancel_event is not None:
                cancel_event.set()
            local_model_proof[0] = None
            if clear_candidates:
                local_model_candidates[0] = ()
                try:
                    local_model_box.configure(values=(), state="disabled")
                except Exception:
                    pass
            if clear_choice:
                suppress_local_choice_trace[0] = True
                try:
                    local_model_choice.set("")
                except Exception:
                    pass
                finally:
                    suppress_local_choice_trace[0] = False
            if clear_candidates and not local_lookup_busy[0]:
                try:
                    local_model_status.set(
                        "Use List installed local models to check this Ollama local endpoint."
                    )
                except Exception:
                    pass

        def local_choice_changed(*_args):
            if suppress_local_choice_trace[0] or not dialog_is_current():
                return
            invalidate_local_lookup(clear_candidates=False, clear_choice=False)
            local_model_status.set("Selection changed. Verify the selected local model before using it.")
            update_fields()

        def local_result_contains_secret(value):
            try:
                secrets = tuple(
                    item for item in (api_key.get(), *current_configured_secrets())
                    if isinstance(item, str) and item
                )
                return _contains_configured_secret(value, secrets)
            except Exception:
                return True

        def finish_local_lookup(token, operation, snapshot, cancel_event, result_queue, thread):
            nonlocal ai_config
            if thread.is_alive():
                try:
                    local_lookup_after[0] = root.after(
                        40, lambda: finish_local_lookup(
                            token, operation, snapshot, cancel_event, result_queue, thread,
                        ),
                    )
                except Exception:
                    cancel_event.set()
                return
            local_lookup_busy[0] = False
            local_lookup_cancel[0] = None
            local_lookup_queue[0] = None
            local_lookup_thread[0] = None
            local_lookup_after[0] = None
            try:
                outcome, value = result_queue.get_nowait()
            except Empty:
                outcome, value = "error", "The local model check could not be completed."
            if (not dialog_is_current() or token != local_lookup_serial[0]
                    or cancel_event.is_set()):
                if dialog_is_current():
                    update_fields()
                return
            try:
                current_snapshot = local_lookup_snapshot()
            except Exception:
                current_snapshot = None
            if current_snapshot != snapshot:
                invalidate_local_lookup()
                local_model_status.set("The selection or settings changed. Start a new local model check.")
                update_fields()
                return
            if outcome != "ok":
                local_model_status.set(value if isinstance(value, str) else
                                       "The local model check could not be completed.")
                update_fields()
                return
            if operation == "list":
                names = tuple(item.name for item in value.models)
                if local_result_contains_secret(names):
                    local_model_candidates[0] = ()
                    local_model_box.configure(values=())
                    local_model_status.set("The local model list could not be shown safely. No model was selected.")
                    update_fields()
                    return
                local_model_candidates[0] = value.models
                suppress_local_choice_trace[0] = True
                try:
                    local_model_choice.set("")
                    local_model_box.configure(
                        values=names, state="readonly" if names else "disabled",
                    )
                finally:
                    suppress_local_choice_trace[0] = False
                if names:
                    withheld = (
                        f" {value.omitted_count} unverified entr{'y was' if value.omitted_count == 1 else 'ies were'} withheld."
                        if value.omitted_count else ""
                    )
                    local_model_status.set(
                        f"Found {len(names)} installed local model(s). Select one and choose Use selected local model. "
                        f"No model was selected automatically.{withheld}"
                    )
                else:
                    local_model_status.set(
                        "No installed model could be verified as local. No model was selected."
                    )
                update_fields()
                return
            verified = value
            if local_result_contains_secret(verified.identity.name):
                local_model_status.set("The selected local model could not be shown safely. No setting was changed.")
                update_fields()
                return
            applying_local_model[0] = True
            suppress_config_traces[0] = True
            try:
                model_name.set(verified.identity.name)
                last_model[0] = model_name.get()
                model_drafts["ollama_local"] = verified.identity.name
                cleared_drafts.discard("ollama_local")
            finally:
                suppress_config_traces[0] = False
            try:
                invalidate_config_edit(
                    "The selected local model was checked. Choose Keep in memory to apply it. "
                    "Each request checks it again before sending.",
                    clear_key=True,
                )
                local_model_proof[0] = verified
                local_model_status.set(
                    f"This installed model supports {verified.modality}. Choose Keep in memory to apply it. "
                    "Each request checks it again before sending."
                )
            finally:
                applying_local_model[0] = False
            update_fields()

        def start_local_lookup(operation, identity=None):
            if not dialog_is_current():
                return
            if selected_provider() != "ollama_local" or mode.get() != "local":
                local_model_status.set("Choose Ollama local before checking installed models.")
                return
            if local_lookup_busy[0]:
                local_model_status.set("A local model check is still finishing. Wait before starting another.")
                return
            if not ollama_local_discovery_slots.acquire(blocking=False):
                local_model_status.set("A local model check is still finishing. Wait before starting another.")
                return
            if operation == "use":
                selected = local_model_choice.get()
                matches = tuple(item for item in local_model_candidates[0] if item.name == selected)
                if len(matches) != 1 or identity is not matches[0]:
                    ollama_local_discovery_slots.release()
                    local_model_status.set("List installed local models and select one before using it.")
                    return
                identity = matches[0]
            else:
                if operation == "verify_typed":
                    typed_model_value = model_name.get().strip()
                    if not typed_model_value:
                        ollama_local_discovery_slots.release()
                        local_model_status.set("Type a model ID before verifying it.")
                        return
                else:
                    typed_model_value = None
                invalidate_local_lookup()
            local_lookup_serial[0] += 1
            token = local_lookup_serial[0]
            cancel_event = Event()
            result_queue = Queue(maxsize=1)
            snapshot = local_lookup_snapshot()
            endpoint_value = endpoint.get()
            modality_value = modality.get()
            local_lookup_cancel[0] = cancel_event
            local_lookup_busy[0] = True
            local_lookup_queue[0] = result_queue
            local_model_proof[0] = None
            local_model_status.set(
                "Checking local model metadata only. No prompt, image or game data is sent."
            )

            def worker():
                try:
                    current = lambda: not cancel_event.is_set() and local_lookup_serial[0] == token
                    client = OllamaLocalClient()
                    if operation == "list":
                        value = client.list_models(endpoint_value, is_current=current)
                    elif operation == "verify_typed":
                        value = client.verify_model(
                            endpoint_value, typed_model_value, modality_value,
                            is_current=current,
                        )
                    else:
                        value = client.verify_model(
                            endpoint_value, identity.name, modality_value,
                            expected_identity=identity, is_current=current,
                        )
                    result = ("ok", value)
                except OllamaLocalError as error:
                    result = ("error", str(error))
                except Exception:
                    result = ("error", "The local model check could not be completed.")
                try:
                    result_queue.put_nowait(result)
                except Exception:
                    pass
                finally:
                    ollama_local_discovery_slots.release()

            thread = Thread(target=worker, name="shadowplayer-ollama-local-check", daemon=True)
            local_lookup_thread[0] = thread
            try:
                local_lookup_after[0] = root.after(
                    40, lambda: finish_local_lookup(
                        token, operation, snapshot, cancel_event, result_queue, thread,
                    ),
                )
                thread.start()
            except Exception:
                cancel_event.set()
                if local_lookup_after[0] is not None:
                    try:
                        root.after_cancel(local_lookup_after[0])
                    except Exception:
                        pass
                    local_lookup_after[0] = None
                if not thread.is_alive():
                    ollama_local_discovery_slots.release()
                local_lookup_busy[0] = False
                local_lookup_cancel[0] = None
                local_lookup_thread[0] = None
                local_model_status.set("The local model check could not be started. No model was selected.")

        def list_installed_local_models():
            start_local_lookup("list")

        def verify_typed_local_model():
            start_local_lookup("verify_typed")

        def use_selected_local_model():
            selected = local_model_choice.get()
            matches = tuple(item for item in local_model_candidates[0] if item.name == selected)
            start_local_lookup("use", matches[0] if len(matches) == 1 else None)

        def close_config():
            if not dialog_is_current():
                return
            invalidate_local_lookup()
            trace_id = local_model_choice_trace[0]
            if trace_id is not None:
                try:
                    local_model_choice.trace_remove("write", trace_id)
                except Exception:
                    pass
            ai_config_dialog[0] = None
            api_key.set("")
            dialog.destroy()

        def dialog_destroyed(event):
            if event.widget is dialog and ai_config_dialog[0] is dialog:
                invalidate_local_lookup()
                trace_id = local_model_choice_trace[0]
                if trace_id is not None:
                    try:
                        local_model_choice.trace_remove("write", trace_id)
                    except Exception:
                        pass
                ai_config_dialog[0] = None

        def invalidate_config_edit(message, *, clear_key=False):
            nonlocal ai_config, ai_local_model_proof
            ai_local_model_proof = None
            if not applying_local_model[0]:
                invalidate_local_lookup()
            clear_reading_baseline()
            if clear_key:
                last_api_key[0] = ""
                api_key.set("")
            ai_config = None
            ai_config_label.set("AI model: not configured (offline by default)")
            invalidate_analysis()
            status.set(message)

        def endpoint_changed(*_args):
            if not dialog_is_current():
                return
            selected = endpoint.get()
            if suppress_config_traces[0]:
                last_endpoint[0] = selected
                return
            if selected != last_endpoint[0]:
                last_endpoint[0] = selected
                invalidate_config_edit(
                    "Endpoint changed. The previous API key, request consent, and AI result were cleared.",
                    clear_key=True,
                )

        def model_changed(*_args):
            if not dialog_is_current():
                return
            selected = model_name.get()
            if suppress_config_traces[0]:
                last_model[0] = selected
                return
            if selected != last_model[0]:
                last_model[0] = selected
                model_drafts[last_provider[0]] = model_selection_value(last_provider[0], selected)
                if selected:
                    cleared_drafts.discard(last_provider[0])
                else:
                    cleared_drafts.add(last_provider[0])
                invalidate_config_edit(
                    "Model changed. The previous API key, request consent, and AI result were cleared.",
                    clear_key=True,
                )
                update_fields()

        def api_key_changed(*_args):
            if not dialog_is_current():
                return
            selected = api_key.get()
            if suppress_config_traces[0]:
                last_api_key[0] = selected
                return
            if selected != last_api_key[0]:
                last_api_key[0] = selected
                invalidate_config_edit(
                    "API key changed. Previous request consent and AI results were cleared."
                )

        def update_fields(_event=None):
            if not dialog_is_current():
                return
            provider_id = selected_provider()
            if provider_id != "custom":
                mode.set(provider_defaults(provider_id)[0])
            mode_box.configure(state="readonly" if provider_id == "custom" else "disabled")
            choices = [OPENROUTER_FREE_LABEL] if provider_id == "openrouter" else []
            for model_id in ai_model_history.get(provider_id, ()):
                label = model_selection_display(provider_id, model_id)
                if label not in choices:
                    choices.append(label)
            model_box.configure(values=tuple(choices))
            if not model_name.get():
                model_help.set("No model selected. Choose a saved model or type a model ID." if choices
                               else "No model selected. Type a model ID.")
            elif provider_id == "openrouter":
                model_help.set("Any Free model uses openrouter/free. Choose a saved model or type a model ID.")
            elif choices:
                model_help.set("Choose a saved model or type a model ID.")
            else:
                model_help.set("You can edit or clear this provider's model ID.")
            vision_allowed = provider_supports_vision(
                provider_id, model_selection_value(provider_id, model_name.get()),
            )
            modality_box.configure(values=("text", "vision") if vision_allowed else ("text",))
            if not vision_allowed:
                modality.set("text")
            cloud = mode.get() == "cloud"
            key_entry.configure(state="normal" if cloud else "disabled")
            local_available = provider_id == "ollama_local" and mode.get() == "local"
            local_model_box.configure(
                state=("readonly" if local_available and local_model_candidates[0] else "disabled"),
            )
            local_list_button.configure(state="normal" if local_available else "disabled")
            selected_local = local_model_choice.get()
            local_use_button.configure(
                state="normal" if local_available and sum(
                    item.name == selected_local for item in local_model_candidates[0]
                ) == 1 else "disabled",
            )
            local_verify_button.configure(
                state="normal" if local_available and bool(model_name.get().strip()) else "disabled",
            )
            if not local_available and not local_lookup_busy[0]:
                local_model_status.set("Select Ollama local to check installed local models.")

        def provider_changed(*_args):
            if not dialog_is_current():
                return
            selected = selected_provider()
            if suppress_config_traces[0]:
                last_provider[0] = selected
                return
            if selected != last_provider[0]:
                previous = last_provider[0]
                model_drafts[previous] = model_selection_value(previous, model_name.get())
                last_provider[0] = selected
                new_mode, default_url = provider_defaults(selected)
                suppress_config_traces[0] = True
                try:
                    mode.set(new_mode)
                    endpoint.set(default_url)
                    selected_model = model_drafts.setdefault(selected, default_model_selection(selected))
                    model_name.set(model_selection_display(selected, selected_model))
                    api_key.set("")
                    modality.set("text")
                finally:
                    suppress_config_traces[0] = False
                last_mode[0] = mode.get()
                last_endpoint[0] = endpoint.get()
                last_model[0] = model_name.get()
                last_api_key[0] = api_key.get()
                last_modality[0] = modality.get()
                invalidate_config_edit(
                    "Provider changed. The previous API key, request consent, and AI result were cleared.",
                    clear_key=True,
                )
            update_fields()

        def mode_changed(*_args):
            if not dialog_is_current():
                return
            selected = mode.get()
            if suppress_config_traces[0]:
                last_mode[0] = selected
                return
            if selected != last_mode[0]:
                last_mode[0] = selected
                invalidate_config_edit(
                    "Connection mode changed. The previous API key, request consent, and AI result were cleared.",
                    clear_key=True,
                )
            update_fields()

        def modality_changed(*_args):
            if not dialog_is_current():
                return
            selected = modality.get()
            if suppress_config_traces[0]:
                last_modality[0] = selected
                return
            if selected != last_modality[0]:
                last_modality[0] = selected
                invalidate_config_edit(
                    "Request mode changed. Previous image consent, confirmations, and AI results were cleared."
                )

        def save_config():
            nonlocal ai_config, ai_local_model_proof
            if not dialog_is_current():
                return
            selected = selected_provider()
            if not model_name.get() and selected in cleared_drafts:
                ai_config = None
                ai_model_selections[selected] = ""
                ai_provider_selection[0] = selected
                invalidate_analysis()
                ai_config_label.set("AI model: not configured (offline by default)")
                status.set("No model is selected. Choose a model before configuring AI.")
                close_config()
                return
            candidate = ProviderConfig(
                mode.get(), endpoint.get(), model_selection_value(selected, model_name.get()),
                api_key.get() if mode.get() == "cloud" else "",
                selected_provider(), modality.get(),
            )
            try:
                candidate.validate()
            except ProviderError as error:
                messagebox.showerror("Invalid model configuration", str(error), parent=dialog)
                return
            selected_local_proof = local_model_proof[0]
            if candidate.provider == "ollama_local":
                if (selected_local_proof is None and ai_config is not None
                        and ai_config.provider == candidate.provider
                        and ai_config.endpoint == candidate.endpoint
                        and ai_config.model == candidate.model
                        and ai_config.modality == candidate.modality
                        and isinstance(ai_local_model_proof, VerifiedLocalModel)
                        and ai_local_model_proof.endpoint == candidate.endpoint
                        and ai_local_model_proof.identity.name == candidate.model
                        and ai_local_model_proof.modality == candidate.modality):
                    selected_local_proof = ai_local_model_proof
                if (not isinstance(selected_local_proof, VerifiedLocalModel)
                        or selected_local_proof.endpoint != candidate.endpoint
                        or selected_local_proof.identity.name != candidate.model
                        or selected_local_proof.modality != candidate.modality):
                    local_model_status.set(
                        "Check the installed local list, choose a model and select Use selected local model first."
                    )
                    status.set("No local model has been confirmed for these settings. No request was sent.")
                    return
            invalidate_analysis()
            ai_config = candidate
            ai_local_model_proof = (
                selected_local_proof if candidate.provider == "ollama_local" else None
            )
            ai_model_selections[candidate.provider] = candidate.model
            history = ai_model_history.get(candidate.provider, ())
            ai_model_history[candidate.provider] = (candidate.model, *(m for m in history if m != candidate.model))[:8]
            ai_provider_selection[0] = candidate.provider
            ai_config_label.set(
                f"AI model: {PROVIDER_LABELS[candidate.provider]} · {candidate.model} · "
                f"{candidate.modality} (session only; no model inference yet)"
            )
            status.set("AI endpoint configured in memory. No model request has been sent.")
            close_config()

        provider.trace_add("write", provider_changed)
        mode.trace_add("write", mode_changed)
        modality.trace_add("write", modality_changed)
        endpoint.trace_add("write", endpoint_changed)
        model_name.trace_add("write", model_changed)
        api_key.trace_add("write", api_key_changed)
        local_model_choice_trace[0] = local_model_choice.trace_add("write", local_choice_changed)
        update_fields()
        ttk.Button(panel, text="Privacy & data use…",
                   command=lambda: open_about(dialog)).grid(row=7, column=0, sticky="w", pady=(10, 0))
        ttk.Button(panel, text="Keep in memory", command=save_config).grid(row=7, column=1, sticky="e", pady=(10, 0))
        dialog.protocol("WM_DELETE_WINDOW", close_config)
        dialog.bind("<Destroy>", dialog_destroyed, add="+")
        dialog.bind("<Escape>", lambda _event: close_config())

    def render_ai_result(result, *, visual_verification=None, source_size=None,
                         png_size=None, frame_change_summary=None,
                         captured_timestamp=None, authorized_source_rect=None,
                         scope_scene_review=None):
        ai_text.set(format_ai_result(
            result, captured_timestamp or frame_timestamp,
            visual_verification=visual_verification,
            source_size=source_size, png_size=png_size,
            frame_change_summary=frame_change_summary,
            authorized_source_rect=authorized_source_rect,
            signal_evidence=current_signal_evidence(),
            scope_scene_review=scope_scene_review,
        ))
        update_ai_buttons()

    def finish_ai_request(mailbox, *, delivered=False):
        nonlocal ai_active_mailbox, ai_worker_busy, ai_worker_token
        nonlocal ai_worker_after, ai_worker_scope
        if ai_active_mailbox is not mailbox:
            return False
        if not delivered:
            discard_scene_history_request(mailbox.request_token)
        if not delivered and numeric_reading_ticket[0] is not None:
            if numeric_reading_ticket[0][0] == mailbox.request_token:
                clear_numeric_reading()
        ai_review_epoch.invalidate()
        mailbox.cancel()
        ai_active_mailbox = None
        ai_worker_busy = False
        ai_worker_token = None
        ai_worker_scope = None
        if ai_worker_after is not None:
            try:
                root.after_cancel(ai_worker_after)
            except Exception:
                pass
        ai_worker_after = None
        return True

    def poll_ai(mailbox, scope_generation, review_ticket):
        nonlocal ai_worker_busy, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        nonlocal ai_worker_scope, ai_active_mailbox, ai_worker_token, ai_result_request_token
        nonlocal ai_visual_verification, ai_location_context
        nonlocal ai_signal_binding
        request_token = mailbox.request_token
        if (ai_active_mailbox is not mailbox or ai_worker_token != request_token
                or not session.accepts_result(scope_generation)):
            return
        ai_worker_after = None
        if not ai_review_epoch.current(review_ticket):
            mailbox.cancel()
            ai_send_gate.revoke(request_token)
            if finish_ai_request(mailbox):
                ai_text.set("The request permission changed. Any late response was discarded.")
                update_ai_buttons()
            return
        try:
            token, result, observation, error_text = mailbox.take()
        except Empty:
            try:
                ai_worker_after = root.after(
                    100, lambda current=mailbox, generation=scope_generation:
                    poll_ai(current, generation, review_ticket),
                )
            except Exception:
                if finish_ai_request(mailbox):
                    ai_send_gate.revoke(request_token)
                    status.set("AI response could not be delivered to the review window. No result was applied.")
                    ai_text.set("AI response delivery failed closed.")
                    update_ai_buttons()
            return
        if token != request_token or ai_active_mailbox is not mailbox:
            return
        request_scope = ai_worker_scope
        if not finish_ai_request(mailbox, delivered=True):
            discard_numeric_reading_request(request_token)
            return
        if request_scope is None:
            clear("AI result discarded because its authorized source snapshot expired.")
            discard_numeric_reading_request(request_token)
            return
        (request_target, request_source, request_frame, request_rect,
         request_source_size, request_display_geometry, request_display_dpi_window,
         request_frame_size, request_masks, request_config,
         request_purpose, request_png_size, request_frame_timestamp,
         request_change_summary, request_frame_id, request_frame_captured_at_ms,
         request_baseline_revision, _request_baseline_frame_id,
         _request_baseline_captured_at_ms, _request_had_manual_reference,
         request_marker_boxes, request_signal_context) = request_scope
        def poll_request_visual_source_is_current():
            return _request_visual_source_is_current(
                request_target, request_source, request_display_geometry,
                request_source_size, request_display_dpi_window,
            )
        if not ai_result_scope_is_current(
                session, scope_generation, api, request_target, target,
                request_source, source_label, frame, request_frame,
                tuple(source_rect) if source_rect is not None else None, request_rect,
                tuple(source_size) if source_size is not None else None, request_source_size,
                tuple(vision_masks), request_masks, ai_config, request_config,
                source_is_current=poll_request_visual_source_is_current,
        ):
            clear("AI result discarded because foreground, source, or request scope changed.")
            discard_numeric_reading_request(request_token)
            return
        if (visual_frame_id != request_frame_id
                or visual_frame_captured_at_ms != request_frame_captured_at_ms):
            clear("AI result discarded because its captured frame is no longer current.")
            discard_numeric_reading_request(request_token)
            return
        if (request_purpose == "scope_reading"
                and request_baseline_revision != reading_baseline_revision):
            request_change_summary = None
        if error_text:
            ai_result_request_token = None
            ai_visual_verification = None
            safe_error = _safe_configured_text(error_text, (request_config.api_key,)
                                               if request_config.api_key else ())
            ai_text.set("AI request failed closed: " + safe_error)
            status.set("No suggestion was applied. Check configuration and the selected image.")
            update_ai_buttons()
            discard_numeric_reading_request(request_token)
            return
        if result is not None:
            configured_secrets = (request_config.api_key,) if request_config.api_key else ()
            if visual_response_contains_configured_secret(result, configured_secrets):
                ai_inspection = ai_observation = None
                ai_visual_verification = None
                ai_reviewed = False
                ai_result_request_token = None
                ai_text.set("AI response contained configured sensitive data; no result was shown or applied.")
                status.set("The response was rejected before it could be displayed or reviewed.")
                update_ai_buttons()
                discard_numeric_reading_request(request_token)
                return
        verification = None
        signal_evidence = None
        scene_review = None
        if result is not None:
            try:
                result_modality = getattr(result, "modality", None)
                if request_config.modality == "vision":
                    expected_modality = (
                        "scope_reading" if request_purpose == "scope_reading" else "vision"
                    )
                    if result_modality != expected_modality:
                        raise ValueError("The response mode did not match the confirmed request")
                    text_rows = tuple(getattr(result, "text", ()) or ())
                    event_rows = tuple(getattr(result, "events", ()) or ())
                    if request_purpose == "signal_review" and request_marker_boxes is not None:
                        signal_evidence = verify_signal_review_evidence(
                            text_rows, event_rows, signal_box=request_marker_boxes[0],
                            paddle_box=request_marker_boxes[1], source_size=request_frame_size,
                            png_size=request_png_size, masks=request_masks,
                        )
                        verification = signal_evidence.verification
                    elif request_purpose == "scope_reading":
                        scene_review = review_scope_reading_scene(
                            result, source_size=request_frame_size,
                            png_size=request_png_size, masks=request_masks,
                        )
                        verification = scene_review.verification
                    else:
                        verification = verify_scope_reading(
                            text_rows, event_rows, source_size=request_frame_size,
                            png_size=request_png_size, masks=request_masks,
                        )
                elif result_modality != "text":
                    raise ValueError("The response mode did not match the confirmed request")
            except ScopeMaskIntersectionError:
                ai_inspection = ai_observation = None
                ai_visual_verification = None
                ai_reviewed = False
                ai_result_request_token = None
                ai_text.set(
                    "The entire vision response was discarded because an observation box "
                    "overlapped masked pixels. Manually review the visible image before a new request."
                )
                status.set("No masked or mixed-boundary model text was displayed or saved. No automatic retry occurred.")
                update_ai_buttons()
                discard_numeric_reading_request(request_token)
                return
            except Exception:
                ai_inspection = ai_observation = None
                ai_visual_verification = None
                ai_reviewed = False
                ai_result_request_token = None
                ai_text.set(
                    "The vision response could not be tied to verified visible pixel bounds. "
                    "The entire response was discarded. Manually review the image."
                )
                status.set("No unverified visual content was displayed or saved. No automatic retry occurred.")
                update_ai_buttons()
                discard_numeric_reading_request(request_token)
                return
        elif request_config.modality == "vision":
            ai_inspection = ai_observation = None
            ai_visual_verification = None
            ai_reviewed = False
            ai_result_request_token = None
            ai_text.set("No visual result was returned. The selected area remains unknown and requires manual review.")
            status.set("No result was applied or retried.")
            update_ai_buttons()
            discard_numeric_reading_request(request_token)
            return
        ai_inspection, ai_observation = result, observation
        ai_visual_verification = verification
        ai_reviewed = False
        ai_result_request_token = request_token
        ai_signal_binding = (
            (request_token, result, verification, signal_evidence, request_signal_context)
            if signal_evidence is not None else None
        )
        result_page = active_page
        try:
            render_ai_result(
                result, visual_verification=verification,
                source_size=request_frame_size, png_size=request_png_size,
                frame_change_summary=request_change_summary,
                captured_timestamp=request_frame_timestamp,
                authorized_source_rect=request_rect,
                scope_scene_review=scene_review,
            )
        except Exception as error:
            if (ai_result_request_token == request_token
                    and ai_inspection is result):
                ai_inspection = ai_observation = None
                ai_visual_verification = None
                ai_signal_binding = None
                ai_reviewed = False
                ai_result_request_token = None
                try:
                    ai_text.set("The response could not be displayed. No suggestion is available; confirm a new request to try again.")
                except Exception:
                    pass
                try:
                    status.set("AI response display failed closed. No suggestion was applied. " +
                               _safe_configured_text(
                                   str(error), (request_config.api_key,)
                                   if request_config.api_key else (),
                               ))
                except Exception:
                    pass
                try:
                    update_ai_buttons()
                except Exception:
                    pass
            discard_numeric_reading_request(request_token)
            return
        if ai_result_request_token != request_token:
            discard_numeric_reading_request(request_token)
            return
        scene_ticket = scene_history_ticket[0]
        if scene_ticket is not None and scene_ticket[0] == request_token:
            scene_api = None
            expected_scene_scope = scene_ticket[2]

            def scene_history_is_current():
                try:
                    return bool(
                        scene_history_ticket[0] is scene_ticket
                        and scene_history_revision[0] == scene_ticket[1]
                        and scene_category_history_opt_in.get() is True
                        and request_purpose == "scope_reading"
                        and result_page == active_page
                        and visual_scope_generation == expected_scene_scope[1]
                        and active_page == expected_scene_scope[2]
                        and ai_config is request_config
                        and id(request_config) == expected_scene_scope[3]
                        and current_reading_scope_key() == expected_scene_scope[0]
                        and ai_result_request_token == request_token
                        and ai_inspection is result
                        and ai_visual_verification is verification
                        and scene_review is not None
                        and scene_review.verification is verification
                        and visual_frame_id == request_frame_id
                        and visual_frame_captured_at_ms == request_frame_captured_at_ms
                        and session.accepts_result(scope_generation)
                        and ai_result_scope_is_current(
                            session, scope_generation, api, request_target, target,
                            request_source, source_label, frame, request_frame,
                            tuple(source_rect) if source_rect is not None else None, request_rect,
                            tuple(source_size) if source_size is not None else None, request_source_size,
                            tuple(vision_masks), request_masks, ai_config, request_config,
                            source_is_current=poll_request_visual_source_is_current,
                        )
                    )
                except Exception:
                    return False

            try:
                if request_purpose != "scope_reading" or scene_review is None:
                    raise ValueError("Scene review unavailable")
                if scene_history_is_current() is not True:
                    raise ValueError("Scene review scope changed")
                scene_api = scene_history_module()
                if scene_history_session[0] is None:
                    scene_history_session[0] = scene_api.SceneHistorySession()
                history = scene_history_session[0].review(
                    scene_review,
                    scope=expected_scene_scope,
                    frame_id=request_frame_id,
                    captured_at_ms=request_frame_captured_at_ms,
                    is_current=scene_history_is_current,
                )
                rendered_scene_history = scene_api.format_scene_history(history)
                if (type(rendered_scene_history) is not str
                        or len(rendered_scene_history) > 8192
                        or _contains_configured_secret(rendered_scene_history, configured_secrets)
                        or scene_history_is_current() is not True):
                    raise ValueError("Scene history could not be verified")
                if not schedule_scene_history_expiry():
                    scene_category_history_text.set(
                        "Local scene comparison is unavailable. Read a new frame to start again."
                    )
                elif scene_history_ticket[0] is scene_ticket:
                    scene_history_ticket[0] = None
                    scene_category_history_text.set(rendered_scene_history)
            except Exception as error:
                stale_error = getattr(scene_api, "StaleSceneReading", None)
                if (isinstance(stale_error, type) and isinstance(error, stale_error)
                        and scene_history_ticket[0] is scene_ticket):
                    scene_history_ticket[0] = None
                    scene_category_history_text.set(
                        "This scene reading is older than the latest confirmed frame. "
                        "The newer scene reference was kept."
                    )
                elif scene_history_ticket[0] is scene_ticket:
                    clear_scene_history()
                    scene_category_history_text.set(
                        "Local scene comparison is unavailable. Read a new frame to start again."
                    )
        ticket = numeric_reading_ticket[0]
        if ticket is not None and ticket[0] == request_token:
            def numeric_is_current():
                return (
                    numeric_reading_ticket[0] == ticket and numeric_reading_opt_in.get() is True
                    and numeric_reading_revision[0] == ticket[1]
                    and visual_scope_generation == ticket[2] and active_page == ticket[3]
                    and ai_result_request_token == request_token and ai_config is request_config
                    and visual_frame_id == request_frame_id
                    and visual_frame_captured_at_ms == request_frame_captured_at_ms
                    and current_reading_scope_key() == request_numeric_scope
                    and ai_result_scope_is_current(
                        session, scope_generation, api, request_target, target,
                        request_source, source_label, frame, request_frame,
                        tuple(source_rect) if source_rect is not None else None, request_rect,
                        tuple(source_size) if source_size is not None else None, request_source_size,
                        tuple(vision_masks), request_masks, ai_config, request_config,
                        source_is_current=poll_request_visual_source_is_current,
                    )
                )

            request_numeric_scope = current_reading_scope_key()
            try:
                if request_purpose != "scope_reading" or verification is None or not numeric_is_current():
                    raise ValueError("Reading unavailable")
                history = numeric_reading_session.review(
                    text_rows, verification,
                    scope=(request_numeric_scope, ticket[2], ticket[3], id(request_config)),
                    frame_id=request_frame_id, captured_at_ms=request_frame_captured_at_ms,
                    is_current=numeric_is_current,
                )
                rendered = format_numeric_reading_history(history)
                if _contains_configured_secret(rendered, configured_secrets) or not numeric_is_current():
                    raise ValueError("Reading unavailable")
                schedule_numeric_reading_expiry(request_token)
                numeric_history_text.set(rendered)
                numeric_reading_ticket[0] = None
            except StaleNumericReading:
                if numeric_reading_ticket[0] == ticket:
                    numeric_reading_ticket[0] = None
                numeric_history_text.set("This reading is older than the latest confirmed reading. The newer baseline was kept.")
            except Exception:
                discard_numeric_reading_request(request_token)
                numeric_history_text.set("Local numeric comparison is unavailable. Review a new frame to start again.")
        if (verification is not None and active_page == result_page
                and ai_result_scope_is_current(
                    session, scope_generation, api, request_target, target,
                    request_source, source_label, frame, request_frame,
                    tuple(source_rect) if source_rect is not None else None, request_rect,
                    tuple(source_size) if source_size is not None else None, request_source_size,
                    tuple(vision_masks), request_masks, ai_config, request_config,
                    source_is_current=poll_request_visual_source_is_current,
                )
                and visual_frame_id == request_frame_id
                and visual_frame_captured_at_ms == request_frame_captured_at_ms):
            ai_location_context = ai_location_fingerprint()
        else:
            ai_location_context = None
        refresh_ai_location_choices()
        if getattr(result, "modality", None) == "scope_reading":
            try:
                status.set("Read-only vision response received. Check the text and region descriptions; completeness is not guaranteed. No action was proposed or executed.")
            except Exception:
                pass
        else:
            try:
                status.set("One model response is ready for review. No game action was executed.")
            except Exception:
                pass

    def inspect_with_ai(purpose="signal_review"):
        nonlocal ai_worker_busy, ai_worker_token, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        nonlocal ai_worker_scope, ai_active_mailbox, ai_request_serial, ai_result_request_token
        nonlocal reading_baseline, reading_baseline_scope
        nonlocal reading_baseline_frame_id, reading_baseline_captured_at_ms
        nonlocal ai_location_context, ai_signal_binding
        if active_page not in ("monitor", "ai_assist"):
            status.set("Open Game Monitor or AI assist to review a request.")
            return
        if ai_worker_busy or ai_review_busy or historical_review_busy:
            status.set("An AI request or review decision is already being prepared. Wait for it to finish.")
            return
        if not _current_visual_source_is_current(target, source_label):
            clear("Foreground or selected source authorization could not be verified; scope was cleared.")
            return
        if ai_config is None:
            status.set("Configure a local or cloud model first. No request was sent.")
            return
        if ai_config.provider == "ollama_local":
            proof = ai_local_model_proof
            if (not isinstance(proof, VerifiedLocalModel)
                    or proof.endpoint != ai_config.endpoint
                    or proof.identity.name != ai_config.model
                    or proof.modality != ai_config.modality):
                status.set(
                    "List installed local models, choose Use selected local model, and keep that selection in memory. "
                    "No model request was sent."
                )
                return
        if frame is None or source_rect is None or source_size is None or source_label is None:
            status.set("Retain and select one authorized image region first.")
            return
        if purpose == "signal_review" and tuple(frame.size) != ANALYSIS_SIZE:
            status.set("Signal Catch review requires the exact 480×300 selected crop. No request was prepared.")
            return
        if purpose == "scope_reading" and ai_config.modality != "vision":
            status.set("Read-only general scope analysis requires explicitly configured vision mode. No provider setting was changed.")
            return
        if ai_config.modality == "vision" and not vision_scope_reviewed.get():
            status.set("Review the selected image and blacked-out exclusions, then check the one-request vision consent box.")
            return
        request_frame_size = tuple(frame.size)
        request_masks = tuple(vision_masks)
        if ai_config.modality == "vision":
            try:
                visible_vision_pixel_count(request_frame_size, request_masks)
            except (TypeError, ValueError, OverflowError):
                try:
                    vision_scope_reviewed.set(False)
                except Exception:
                    pass
                status.set("No vision request was prepared because the selected crop has no valid unmasked pixels.")
                return
        clear_location_preview()
        ai_location_context = None
        ai_signal_binding = None
        refresh_ai_location_choices()
        previous_inspection = ai_inspection
        previous_observation = ai_observation
        previous_reviewed = ai_reviewed
        previous_result_request_token = ai_result_request_token
        if preview_running:
            pause_monitoring()
        scope_generation = session.generation
        request_config = ai_config
        request_local_model_proof = ai_local_model_proof
        request_page = active_page
        request_scope_generation = visual_scope_generation
        request_frame = frame
        request_target = target
        request_source = source_label
        request_rect = tuple(source_rect)
        request_source_size = tuple(source_size)
        request_display_geometry = visual_scope_display_geometry
        request_display_dpi_window = primary_display_dpi_window[0]
        request_frame_timestamp = frame_timestamp
        request_frame_id = visual_frame_id
        request_frame_captured_at_ms = visual_frame_captured_at_ms
        request_signal_context = signal_review_context(
            request_frame, request_frame_id, request_frame_captured_at_ms, request_scope_generation,
            request_config, request_target, request_source, request_rect, request_masks, request_page,
        )
        request_marker_boxes = None
        request_png_size = None
        request_change_summary = None
        scope_key = current_reading_scope_key()
        if purpose == "scope_reading":
            if reading_baseline is not None and reading_baseline_scope != scope_key:
                clear_reading_baseline()
            elif local_change_reference is not None:
                clear_reading_baseline(preserve_numeric=True)
        request_baseline_revision = reading_baseline_revision
        request_had_manual_reference = local_change_reference is not None
        request_baseline_frame_id = None
        request_baseline_captured_at_ms = None
        request_reading_baseline = None
        if purpose == "scope_reading" and not request_had_manual_reference:
            request_reading_baseline = _ai_reading_baseline_for_request(
                reading_baseline, reading_baseline_scope, scope_key,
                reading_baseline_frame_id, request_frame_id,
                reading_baseline_captured_at_ms, request_frame_captured_at_ms,
            )
            if request_reading_baseline is not None:
                request_baseline_frame_id = reading_baseline_frame_id
                request_baseline_captured_at_ms = reading_baseline_captured_at_ms
        ai_request_serial += 1
        request_token = ai_request_serial
        if purpose == "scope_reading" and numeric_reading_opt_in.get() is True:
            numeric_reading_ticket[0] = (
                request_token, numeric_reading_revision[0], request_scope_generation, request_page,
            )
        else:
            clear_numeric_reading()
        mailbox = AIRequestMailbox(request_token)
        ai_active_mailbox = mailbox
        if purpose == "scope_reading" and scene_category_history_opt_in.get() is True:
            scene_history_ticket[0] = (
                request_token,
                scene_history_revision[0],
                (scope_key, request_scope_generation, request_page, id(request_config)),
                object(),
            )
        else:
            clear_scene_history()
        review_ticket = ai_review_epoch.begin()
        if review_ticket is None:
            mailbox.cancel()
            finish_ai_request(mailbox)
            status.set("A request review is already active. No request was sent.")
            return
        ai_worker_busy = True
        ai_worker_token = request_token
        ai_worker_scope = (
            request_target, request_source, request_frame, request_rect,
            request_source_size, request_display_geometry, request_display_dpi_window,
            request_frame_size, request_masks, request_config,
            purpose, request_png_size, request_frame_timestamp, request_change_summary,
            request_frame_id, request_frame_captured_at_ms, request_baseline_revision,
            request_baseline_frame_id, request_baseline_captured_at_ms,
            request_had_manual_reference, request_marker_boxes, request_signal_context,
        )
        try:
            update_ai_buttons()
        except Exception:
            mailbox.cancel()
            if finish_ai_request(mailbox):
                try:
                    update_ai_buttons()
                    status.set("AI request preparation could not update its controls. No request was sent.")
                except Exception:
                    pass
            return
        image_png = None
        context = {}
        observation = None
        request_client = None
        prepared_request = None

        def request_visual_source_is_current():
            return _source_callback_is_current(
                lambda: _request_visual_source_is_current(
                    request_target, request_source, request_display_geometry,
                    request_source_size, request_display_dpi_window,
                ),
                api, request_target, request_source, None,
            )

        def request_scope_is_current():
            return (
                ai_review_epoch.current(review_ticket)
                and active_page == request_page and visual_scope_generation == request_scope_generation
                and ai_active_mailbox is mailbox and ai_worker_token == request_token
                and ai_worker_busy and ai_result_scope_is_current(
                    session, scope_generation, api, request_target, target,
                    request_source, source_label, frame, request_frame,
                    tuple(source_rect) if source_rect is not None else None, request_rect,
                    tuple(source_size) if source_size is not None else None, request_source_size,
                    tuple(vision_masks), request_masks, ai_config, request_config,
                    source_is_current=request_visual_source_is_current,
                )
                and (request_config.provider != "ollama_local" or (
                    isinstance(request_local_model_proof, VerifiedLocalModel)
                    and ai_local_model_proof is request_local_model_proof
                    and request_local_model_proof.endpoint == request_config.endpoint
                    and request_local_model_proof.identity.name == request_config.model
                    and request_local_model_proof.modality == request_config.modality
                ))
                and visual_frame_id == request_frame_id
                and visual_frame_captured_at_ms == request_frame_captured_at_ms
            )

        def request_reading_reference_is_current():
            return (
                purpose != "scope_reading"
                or request_baseline_revision == reading_baseline_revision
            )

        def request_reading_baseline_update_is_current():
            return (
                _ai_reading_baseline_update_is_current(
                    scope_key, current_reading_scope_key(),
                    request_frame_id, visual_frame_id,
                    request_frame_captured_at_ms, visual_frame_captured_at_ms,
                    request_baseline_revision, reading_baseline_revision,
                    request_had_manual_reference=request_had_manual_reference,
                    manual_reference_present=local_change_reference is not None,
                )
                and request_scope_is_current()
            )

        try:
            request_config.validate()
            if not request_scope_is_current():
                raise ValueError("Foreground or selected source authorization changed")
            with apply_exclusion_masks(request_frame, request_masks) as masked_frame:
                if request_config.modality == "vision":
                    visible_vision_pixel_count(tuple(masked_frame.size), request_masks)
                if purpose == "scope_reading":
                    request_change_summary = summarize_frame_changes(
                        request_reading_baseline, masked_frame, masks=request_masks,
                    )
                    request_reading_baseline = None
                    local_summary = format_frame_change_summary(request_change_summary)
                    prepared = prepare_masked_png(
                        masked_frame, mask_applied=True, masks=request_masks,
                    )
                    image_png = prepared.png_bytes
                    request_png_size = (prepared.width, prepared.height)
                    analysis_text.set(local_summary)
                else:
                    observation = analyze_retained_scope(
                        masked_frame, api, request_target, source_label,
                        request_rect, source_size,
                    )
                    context = {"dx": observation.dx, "dy": observation.dy}
                    if request_config.modality == "vision":
                        prepared = prepare_masked_png(
                            masked_frame, mask_applied=True, masks=request_masks,
                        )
                        image_png = prepared.png_bytes
                        request_png_size = (prepared.width, prepared.height)
                        if request_png_size != ANALYSIS_SIZE:
                            raise ValueError(
                                "Signal Catch vision requires the exact 480×300 PNG."
                            )
                        from shadowplayer_worker.practice.visual_play import marker_bounds
                        from io import BytesIO
                        try:
                            with Image.open(BytesIO(image_png)) as request_image:
                                request_marker_boxes = marker_bounds(request_image)
                        except (ValueError, OSError):
                            request_marker_boxes = None
                request_client = MultimodalClient(request_config)
                prepared_request = request_client.prepare_request(
                    image_png, context, purpose=purpose,
                )
        except Exception:
            if not request_scope_is_current():
                if ai_active_mailbox is mailbox:
                    clear("Foreground or selected source authorization changed; scope was cleared.")
                return
            status.set(REVIEW_ERROR)
            if finish_ai_request(mailbox):
                try:
                    update_ai_buttons()
                except Exception:
                    pass
            return

        if not request_scope_is_current():
            if ai_active_mailbox is mailbox:
                clear("Foreground or selected source authorization changed; scope was cleared.")
            return

        ai_worker_scope = (
            request_target, request_source, request_frame, request_rect,
            request_source_size, request_display_geometry, request_display_dpi_window,
            request_frame_size, request_masks, request_config,
            purpose, request_png_size, request_frame_timestamp, request_change_summary,
            request_frame_id, request_frame_captured_at_ms, request_baseline_revision,
            request_baseline_frame_id, request_baseline_captured_at_ms,
            request_had_manual_reference, request_marker_boxes, request_signal_context,
        )

        try:
            request_review = build_request_review(
                prepared_request, image_png, config=request_config, context=context, purpose=purpose,
                source_size=request_source_size, source_rect=request_rect,
                source_label=request_source, mask_count=len(request_masks),
            )
        except RequestReviewError:
            mailbox.cancel()
            if finish_ai_request(mailbox):
                status.set(REVIEW_ERROR)
                update_ai_buttons()
            return

        def review_is_current():
            return (
                request_scope_is_current() and request_reading_reference_is_current()
                and (request_config.modality != "vision" or vision_scope_reviewed.get() is True)
            )

        confirmed = review_ai_request(root, request_review, is_current=review_is_current)

        if not request_scope_is_current():
            if ai_active_mailbox is mailbox:
                if not _current_visual_source_is_current(target, source_label):
                    clear("Foreground or selected source authorization changed; scope was cleared.")
                elif finish_ai_request(mailbox):
                    status.set("Review closed. The selection or settings changed. No request was sent.")
                    update_ai_buttons()
            return
        if confirmed is not True:
            status.set("AI request cancelled. No model request was sent.")
            if finish_ai_request(mailbox):
                update_ai_buttons()
            return

        if not request_reading_reference_is_current():
            status.set(
                "The local comparison reference changed during confirmation. "
                "No request was sent; confirm the current single-frame read again."
            )
            if finish_ai_request(mailbox):
                update_ai_buttons()
            return

        if not request_scope_is_current():
            if ai_active_mailbox is mailbox:
                clear("Foreground, source, or request scope changed before sending; scope was cleared.")
            return
        if request_config.modality == "vision" and not vision_scope_reviewed.get():
            status.set("The selected scope changed during confirmation. No image was sent.")
            if finish_ai_request(mailbox):
                update_ai_buttons()
            return

        configuration = request_config
        ai_inspection = ai_observation = None
        ai_reviewed = False
        ai_result_request_token = None
        try:
            ai_text.set("One explicitly confirmed model request is in progress…")
            ai_send_gate.arm(request_token)
            update_ai_buttons()
        except Exception:
            ai_send_gate.revoke(request_token)
            mailbox.cancel()
            ai_inspection = previous_inspection
            ai_observation = previous_observation
            ai_reviewed = previous_reviewed
            ai_result_request_token = previous_result_request_token
            if finish_ai_request(mailbox):
                try:
                    ai_text.set("The confirmed request could not be prepared. No request was sent; the previous review remains available.")
                    status.set(REVIEW_ERROR)
                    update_ai_buttons()
                except Exception:
                    pass
            return

        def request_once():
            if not mailbox.claim_worker():
                return
            if not ai_transport_slots.acquire(blocking=False):
                ai_send_gate.revoke(request_token)
                mailbox.publish((
                    request_token, None, None,
                    "Previous authorized requests are still completing. No request was sent.",
                ))
                return
            try:
                if not request_scope_is_current():
                    raise PermissionError("Foreground or selected source authorization changed before sending")
                if not request_reading_reference_is_current():
                    raise PermissionError("The local comparison reference changed before sending")

                def authorize_after_preflight():
                    def authorize_current_scope():
                        try:
                            if (request_scope_is_current() is not True
                                    or request_reading_reference_is_current() is not True):
                                return False
                            authorized = authorize_ai_transport(
                                ai_send_gate, request_token, api, request_target, request_source,
                                source_is_current=request_visual_source_is_current,
                            )
                            if not authorized:
                                ai_send_gate.revoke(request_token)
                            return authorized is True
                        except Exception:
                            ai_send_gate.revoke(request_token)
                            return False
                    return mailbox.authorize_send(authorize_current_scope)

                result = request_client.inspect(
                    image_png, context, confirmed=True,
                    purpose=purpose,
                    prepared_request=prepared_request,
                    preflight_is_current=request_scope_is_current,
                    local_expected_identity=(
                        request_local_model_proof.identity
                        if isinstance(request_local_model_proof, VerifiedLocalModel) else None
                    ),
                    local_expected_endpoint=(
                        request_local_model_proof.endpoint
                        if isinstance(request_local_model_proof, VerifiedLocalModel) else None
                    ),
                    authorize_send=authorize_after_preflight,
                )
                if (not session.accepts_result(scope_generation)
                        or not request_visual_source_is_current()):
                    entry = (
                        request_token, None, None,
                        "Foreground or selected source changed; response discarded",
                    )
                else:
                    request_observation = (
                        (observation.dx, observation.dy) if observation is not None else None
                    )
                    entry = (request_token, result, request_observation, None)
            except Exception as error:
                ai_send_gate.revoke(request_token)
                detail = (
                    str(error) if isinstance(error, (ProviderError, PermissionError))
                    else "provider request did not complete"
                )
                safe_detail = _safe_configured_text(
                    f"{type(error).__name__}: {detail}",
                    (request_config.api_key,) if request_config.api_key else (),
                )
                entry = (request_token, None, None, safe_detail)
            finally:
                ai_transport_slots.release()
            mailbox.publish(entry)

        request_thread = None
        try:
            ai_worker_after = root.after(
                100, lambda current=mailbox, generation=scope_generation, ticket=review_ticket:
                poll_ai(current, generation, ticket),
            )
            request_thread = Thread(target=request_once, daemon=True)
            request_thread.start()
        except Exception:
            request_was_sent = mailbox.cancel()
            ai_send_gate.revoke(request_token)
            if ai_worker_after is not None:
                try:
                    root.after_cancel(ai_worker_after)
                except Exception:
                    pass
                ai_worker_after = None
            if finish_ai_request(mailbox):
                if not request_was_sent:
                    ai_inspection = previous_inspection
                    ai_observation = previous_observation
                    ai_reviewed = previous_reviewed
                    ai_result_request_token = previous_result_request_token
                try:
                    ai_text.set(
                        "AI request could not start. No result was applied."
                        if not request_was_sent else
                        "A request was authorized for sending and may have reached the provider; any late result was discarded."
                    )
                    status.set(
                        "AI request did not start safely. No request was sent."
                        if not request_was_sent else
                        "AI request startup failed after send authorization. Its response was discarded."
                    )
                except Exception:
                    pass
                try:
                    update_ai_buttons()
                except Exception:
                    pass
            return
        if purpose == "scope_reading":
            if request_reading_baseline_update_is_current():
                try:
                    next_baseline = apply_exclusion_masks(request_frame, request_masks)
                except Exception:
                    clear_reading_baseline(invalidate_pending=False)
                else:
                    if request_reading_baseline_update_is_current():
                        if reading_baseline is not None:
                            reading_baseline.close()
                        reading_baseline = next_baseline
                        reading_baseline_scope = scope_key
                        reading_baseline_frame_id = request_frame_id
                        reading_baseline_captured_at_ms = request_frame_captured_at_ms
                    else:
                        next_baseline.close()
            elif (not request_had_manual_reference and local_change_reference is None
                    and request_baseline_revision == reading_baseline_revision
                    and request_scope_is_current()
                    and current_reading_scope_key() == scope_key):
                clear_reading_baseline(invalidate_pending=False)
        if request_config.modality == "vision":
            try:
                consume_vision_review()
            except Exception:
                clear_numeric_reading()
                ai_review_epoch.invalidate()
        try:
            update_ai_buttons()
        except Exception:
            pass

    def review_ai(accepted):
        nonlocal model, model_source, model_source_category, ai_reviewed, review_examples
        nonlocal ai_reviews, ai_review_busy, ai_review_token
        nonlocal ai_inspection, ai_observation, ai_result_request_token
        if type(accepted) is not bool:
            status.set("Choose an explicit accept or reject decision.")
            return
        if ai_worker_busy or ai_review_busy or historical_review_busy:
            status.set("An AI request or review decision is already in progress.")
            return
        if ai_reviewed:
            status.set("This suggestion was already reviewed.")
            return
        review_inspection = ai_inspection
        review_suggestion = getattr(review_inspection, "suggestion", None)
        review_request_token = ai_result_request_token
        if (review_suggestion is None or review_suggestion.action is None
                or type(review_request_token) is not int):
            status.set("There is no current confident action suggestion to review.")
            return
        review_visual_verification = ai_visual_verification
        review_signal_binding = ai_signal_binding
        review_signal_evidence = current_signal_evidence()
        if accepted and not visual_action_review_is_allowed(
                review_inspection, review_visual_verification, review_signal_evidence):
            status.set(
                "This vision suggestion has insufficient or conflicting visible evidence and cannot be accepted as a training label."
            )
            return

        review_generation = session.generation
        review_observation = ai_observation
        review_frame = frame
        review_target = target
        review_source = source_label
        review_rect = tuple(source_rect) if source_rect is not None else None
        review_source_size = tuple(source_size) if source_size is not None else None
        review_display_geometry = visual_scope_display_geometry
        review_display_dpi_window = primary_display_dpi_window[0]
        review_masks = tuple(vision_masks)
        review_config = ai_config
        base_revision = teach_round_revision
        base_model = model
        base_model_rows = learning_model_row_snapshot(model) if model is not None else None
        base_model_quality = getattr(model, "teach_quality", None)
        base_temporal = temporal_policy
        base_temporal_runtime = temporal_runtime_policy
        base_examples = tuple(review_examples)
        base_ledger = ai_reviews
        base_ledger_records = tuple(ai_reviews.records)
        base_model_source = model_source
        base_model_category = model_source_category
        base_page = active_page
        base_strategy = imitation_strategy.get()
        base_controllers = tuple(
            (controller, getattr(controller, "policy", None))
            for controller in (teach_controller, imitate_controller)
            if controller is not None
        )
        review_token = object()
        ai_review_token = review_token
        ai_review_busy = True
        review_committed = False
        controller_snapshot = ()
        try:
            update_ai_buttons()
        except Exception as error:
            ai_review_busy = False
            ai_review_token = None
            try:
                status.set("Review controls could not be disabled safely. No decision was applied. " +
                           _safe_configured_text(str(error), current_configured_secrets()))
            except Exception:
                pass
            return

        def review_scope_is_current():
            return (
                ai_review_busy and ai_review_token is review_token
                and ai_result_request_token == review_request_token
                and not ai_reviewed and ai_inspection is review_inspection
                and ai_visual_verification is review_visual_verification
                and ai_signal_binding is review_signal_binding
                and (not accepted or getattr(review_inspection, "modality", None) != "vision"
                     or current_signal_evidence() is review_signal_evidence)
                and ai_observation == review_observation
                and review_context_is_current(
                    session, review_generation, review_inspection, review_suggestion,
                    review_observation, review_frame, review_target,
                    ai_inspection, ai_observation, frame, target,
                )
                and ai_result_scope_is_current(
                    session, review_generation, api, review_target, target,
                    review_source, source_label, frame, review_frame,
                    tuple(source_rect) if source_rect is not None else None, review_rect,
                    tuple(source_size) if source_size is not None else None, review_source_size,
                    tuple(vision_masks), review_masks, ai_config, review_config,
                    source_is_current=lambda: _request_visual_source_is_current(
                        review_target, review_source, review_display_geometry,
                        review_source_size, review_display_dpi_window,
                    ),
                )
            )

        def learning_state_is_current(*, expected_controllers=None):
            try:
                current_rows = (
                    learning_model_row_snapshot(model) if model is not None else None
                )
                current_controllers = tuple(
                    (controller, getattr(controller, "policy", None))
                    for controller in (teach_controller, imitate_controller)
                    if controller is not None
                )
            except Exception:
                return False
            if expected_controllers is None:
                expected_controllers = base_controllers
            return (
                teach_round_revision == base_revision and model is base_model
                and current_rows == base_model_rows
                and getattr(model, "teach_quality", None) == base_model_quality
                and temporal_policy is base_temporal
                and temporal_runtime_policy is base_temporal_runtime
                and tuple(review_examples) == base_examples
                and ai_reviews is base_ledger
                and tuple(ai_reviews.records) == base_ledger_records
                and model_source == base_model_source
                and model_source_category == base_model_category
                and active_page == base_page
                and imitation_strategy.get() == base_strategy
                and (
                    len(current_controllers) == len(expected_controllers)
                    and all(
                        current[0] is expected[0] and current[1] is expected[1]
                        for current, expected in zip(current_controllers, expected_controllers)
                    )
                )
            )

        def request_and_learning_state_are_current():
            return review_scope_is_current() and learning_state_is_current()

        def rollback_controller_snapshot():
            nonlocal controller_snapshot
            if not controller_snapshot:
                return
            restored = run_teach_policy_state_sync(
                teach_round_policy_sync,
                lambda: restore_controller_policies_individually(controller_snapshot),
            )
            if not restored:
                raise ControllerPolicyRollbackError(
                    "One or more controllers could not restore their prior policy"
                )
            controller_snapshot = ()

        configured_secrets = (
            (review_config.api_key,)
            if review_config is not None and review_config.api_key else ()
        )

        def selected_review_source_is_unchanged():
            return (
                ai_result_request_token == review_request_token
                and target == review_target and source_label == review_source
                and frame is review_frame
                and (tuple(source_rect) if source_rect is not None else None) == review_rect
                and (tuple(source_size) if source_size is not None else None) == review_source_size
                and tuple(vision_masks) == review_masks
            )

        def discard_review_suggestion_if_current():
            nonlocal ai_inspection, ai_observation, ai_result_request_token, ai_reviewed
            if ai_result_request_token != review_request_token:
                return False
            try:
                invalidate_analysis()
            except Exception:
                ai_inspection = ai_observation = None
                ai_result_request_token = None
                ai_reviewed = False
                try:
                    vision_scope_reviewed.set(False)
                except Exception:
                    pass
            return True

        try:
            if not _current_visual_source_is_current(review_target, review_source):
                if selected_review_source_is_unchanged():
                    clear("Foreground or selected source authorization could not be verified; scope was cleared.")
                return
            if not request_and_learning_state_are_current():
                status.set("The suggestion or learning data changed before review. No decision was applied.")
                return
            try:
                reason = simpledialog.askstring(
                    "Review AI suggestion",
                    "State why you accept (required) or reject (optional); up to 500 characters.",
                    parent=root,
                )
            except Exception as error:
                status.set("Review dialog failed. No decision was applied. " +
                           _safe_configured_text(str(error), configured_secrets))
                return
            if not request_and_learning_state_are_current():
                status.set("The suggestion, authorization, or learning data changed during review. No decision was applied.")
                return
            if reason is None:
                return
            reason = reason.strip()
            if len(reason) > 500:
                status.set("Review reason must be 500 characters or fewer.")
                return
            if accepted and not reason:
                status.set("Enter a reason before accepting the suggestion.")
                return
            sensitive_values = [
                reason, _safe_visual_display_text(reason),
                review_suggestion.reason,
                _safe_visual_display_text(review_suggestion.reason),
            ]
            if review_config is not None:
                sensitive_values.extend((review_config.model, review_config.endpoint))
            if _contains_configured_secret(sensitive_values, current_configured_secrets()):
                status.set("The response or review reason contains configured sensitive data. Nothing was recorded or trained; enter a different reason.")
                return

            candidate = prepare_ai_review_candidate(
                model, review_examples, ai_reviews, review_suggestion,
                review_observation, accepted, reason,
                model_factory=PlayStyle, ledger_factory=ReviewLedger,
                add_label=add_accepted_action_label,
                can_append=can_append_reviewed_ai_example,
                append_example=append_reviewed_ai_example,
                mode=review_config.mode if review_config is not None else "local",
                model_name=review_config.model if review_config is not None else "unknown",
                provider=review_config.provider if review_config is not None else "custom",
                sample_mode=review_config.mode if review_config is not None else "unknown",
                configured_secrets=current_configured_secrets(),
            )
            candidate_source_category = (
                aggregate_source_categories(
                    item.source_category for item in candidate.examples
                )
                if candidate.model_changed else base_model_category
            )
            candidate_model_source = (
                "AI-assisted in-memory update; export to persist"
                if candidate.model_changed else base_model_source
            )
            if not request_and_learning_state_are_current():
                status.set("The learning data changed while preparing this decision. It remains reviewable.")
                return

            if candidate.model_changed:
                supplement_active = bool(teach_round_active)
                try:
                    supplement_active = supplement_active or bool(
                        getattr(teach_controller, "supplement_active", False)
                    )
                except Exception:
                    supplement_active = True
                if supplement_active:
                    try:
                        confirmed_stop = messagebox.askokcancel(
                            "Stop supplementary Teach",
                            "Accepting this AI label changes the learning data. Stop the active supplementary Teach first? Any captured rows will remain review-only until you review them.",
                            parent=root,
                        )
                    except Exception as error:
                        status.set("Teach could not be safely interrupted. No learning change was applied. " +
                                   _safe_configured_text(str(error), current_configured_secrets()))
                        return
                    if confirmed_stop is not True:
                        status.set("AI acceptance cancelled. The active Teach supplement and learning data were kept.")
                        return
                if (not review_scope_is_current()
                        or not learning_state_is_current(expected_controllers=base_controllers)):
                    status.set("The request or learning data changed before Teach could stop. No decision was applied.")
                    return
                if not stop_active_teach_supplement(
                        "An accepted AI label is changing the learning data; the active Teach supplement was stopped first."):
                    status.set("The AI label was not adopted because the active Teach supplement did not stop safely.")
                    return
                source_authorized = _current_visual_source_is_current(review_target, review_source)
                post_stop_secrets = [
                    reason, _safe_visual_display_text(reason),
                    review_suggestion.reason,
                    _safe_visual_display_text(review_suggestion.reason),
                ]
                if review_config is not None:
                    post_stop_secrets.extend((review_config.model, review_config.endpoint))
                if (not review_scope_is_current() or not source_authorized
                        or not learning_state_is_current(expected_controllers=base_controllers)
                        or _contains_configured_secret(
                            post_stop_secrets, current_configured_secrets(),
                        )):
                    if not source_authorized and selected_review_source_is_unchanged():
                        clear("Foreground or selected source authorization changed; scope was cleared.")
                        return
                    if (review_scope_is_current()
                            and learning_state_is_current(expected_controllers=base_controllers)):
                        status.set("Authorization, source, sensitive values, or learning data changed after Teach stopped. No label was adopted.")
                    return

                updates = []
                if teach_controller is not None:
                    updates.append((teach_controller, candidate.model))
                if imitation_strategy.get() == "PlayStyle" and imitate_controller is not None:
                    updates.append((imitate_controller, candidate.model))
                expected_controller_policies = {
                    id(controller): candidate.model for controller, _ in updates
                }
                expected_controllers = tuple(
                    (controller, expected_controller_policies.get(id(controller), previous))
                    for controller, previous in base_controllers
                )
                try:
                    ai_controller_sync_quality[0] = getattr(candidate.model, "teach_quality", None)
                    ai_controller_sync_active[0] = True
                    ai_controller_sync_failed[0] = False
                    controller_snapshot = run_teach_policy_state_sync(
                        teach_round_policy_sync,
                        lambda: replace_controller_policies_transactionally(updates),
                    )
                finally:
                    ai_controller_sync_active[0] = False
                    ai_controller_sync_quality[0] = None
                if ai_controller_sync_failed[0]:
                    try:
                        rollback_controller_snapshot()
                    except Exception as rollback_error:
                        for controller, _previous in controller_snapshot:
                            try:
                                controller.stop("AI learning state could not be committed safely.")
                            except Exception:
                                pass
                        raise ControllerPolicyRollbackError(
                            "Controller quality callback changed during policy synchronization"
                        ) from rollback_error
                    if review_scope_is_current():
                        status.set("A controller reported inconsistent quality during synchronization. No AI decision was applied.")
                    return
                scope_current_after_sync = review_scope_is_current()
                learning_current_after_sync = learning_state_is_current(
                    expected_controllers=expected_controllers,
                )
                source_authorized_after_sync = _current_visual_source_is_current(review_target, review_source)
                post_sync_values = [
                    reason, _safe_visual_display_text(reason),
                    review_suggestion.reason,
                    _safe_visual_display_text(review_suggestion.reason),
                ]
                if review_config is not None:
                    post_sync_values.extend((review_config.model, review_config.endpoint))
                secret_free_after_sync = not _contains_configured_secret(
                    post_sync_values, current_configured_secrets(),
                )
                if (not scope_current_after_sync or not learning_current_after_sync
                        or not source_authorized_after_sync or not secret_free_after_sync):
                    try:
                        rollback_controller_snapshot()
                    except Exception as rollback_error:
                        for controller, _previous in controller_snapshot:
                            try:
                                controller.stop("AI learning state could not be committed safely.")
                            except Exception:
                                pass
                        raise ControllerPolicyRollbackError(
                            "The request became stale and controller rollback failed"
                        ) from rollback_error
                    if (not source_authorized_after_sync
                            and selected_review_source_is_unchanged()):
                        clear("Foreground or selected source authorization changed; scope was cleared.")
                    elif review_scope_is_current():
                        status.set("The request or learning data changed during controller synchronization. No decision was applied.")
                    return

            elif not request_and_learning_state_are_current():
                status.set("The request or learning data changed before this decision could be recorded.")
                return

            if candidate.model_changed:
                model = candidate.model
                review_examples = candidate.examples
                model_source_category = candidate_source_category
                model_source = candidate_model_source
            ai_reviews = candidate.ledger
            ai_reviewed = True
            review_committed = True

            if candidate.model_changed:
                invalidate_teach_round_state(
                    "An accepted AI label changed the learning data. Supplement plans and undo were invalidated."
                )
                session.result = None
                analysis_text.set("")
                try:
                    render_review_examples()
                    refresh_learning_summary()
                except Exception:
                    status.set("The AI decision and learning update were saved in memory, but the review display could not refresh. This suggestion will not be applied again.")
                else:
                    if model.ready:
                        status.set(f"Accepted one labeled sample; local model now has {model.sample_count} samples.")
                    else:
                        status.set(f"Accepted one label ({model.sample_count} collected); more varied labels are needed to train.")
            elif accepted:
                status.set(
                    "Suggestion review was recorded, but the training label was not added. "
                    "The row limit, sample mapping, or frozen model prevented a safe update; export or remove a row first."
                )
                try:
                    append_log_event(
                        "AI review: user accepted the suggestion, but the application-level "
                        "sample capacity/provenance or frozen-model preflight prevented a training change."
                    )
                except Exception:
                    pass
            else:
                status.set("Suggestion rejected. The model and training samples were not changed.")
            try:
                update_ai_buttons()
            except Exception:
                status.set("The AI decision was committed. The review controls could not refresh; this suggestion remains marked as reviewed.")
        except ControllerPolicyRollbackError:
            for controller, _previous in base_controllers:
                try:
                    controller.stop("AI learning state could not be committed safely.")
                except Exception:
                    pass
            if not review_committed:
                discard_review_suggestion_if_current()
            if review_committed:
                status.set("The review decision was committed, but a controller update failed afterward. The affected controls were stopped.")
            elif ai_review_busy and ai_review_token in (review_token, None):
                status.set("The AI decision was not applied because an embedded controller could not restore its prior policy. The affected controls were stopped and the suggestion was discarded.")
        except Exception as error:
            if review_committed:
                try:
                    status.set("The review decision was committed. A later display update failed, so this suggestion will not be applied again.")
                except Exception:
                    pass
            elif ai_review_busy and ai_review_token is review_token:
                if controller_snapshot:
                    try:
                        rollback_controller_snapshot()
                    except Exception as rollback_error:
                        for controller, _previous in controller_snapshot:
                            try:
                                controller.stop("AI learning state could not be committed safely.")
                            except Exception:
                                pass
                        discard_review_suggestion_if_current()
                        status.set("The learning decision was not applied because controller restoration failed. The affected controls were stopped and the suggestion was discarded. " +
                                   _safe_configured_text(str(rollback_error), current_configured_secrets()))
                    else:
                        status.set("Review could not be applied; the previous model was restored and the suggestion remains available for retry. " +
                                   _safe_configured_text(str(error), current_configured_secrets()))
                else:
                    status.set("Review could not be applied; the suggestion remains available for retry. " +
                               _safe_configured_text(str(error), current_configured_secrets()))
        finally:
            if ai_review_busy and ai_review_token in (review_token, None):
                ai_review_busy = False
                ai_review_token = None
                try:
                    update_ai_buttons()
                except Exception:
                    pass

    @run_one_export_at_a_time
    def export_numeric_selection():
        if (active_page != "learning_data" or learning_tabs.select() != str(learning_content)
                or comparison_busy or teach_round_busy or teach_round_active or learning_change_busy[0]):
            status.set("Open the numeric review and wait for other operations to finish.")
            return
        selected = tuple(review_tree.selection())
        watch = dict(
            watch_model=True, require_model_alignment=True, watch_examples=True,
            watch_pending_teach=True, watch_strategy=True, watch_numeric_selection=True,
        )
        before = capture_export_context(**watch)
        if before is None:
            status.set("The current training and review rows do not match. No copy was exported.")
            return
        expected_pause = [False]
        if not prepare_learning_file_dialog(on_preview_paused=lambda: expected_pause.__setitem__(0, True)):
            status.set("The learning state changed or could not be paused. No copy was exported.")
            return
        preflight_watch = dict(watch, numeric_epoch_offset=int(expected_pause[0]))
        if not export_context_is_current(preflight_watch, before):
            status.set("The learning state changed or could not be paused. No copy was exported.")
            return
        context = capture_export_context(**watch)
        if context is None:
            status.set("The current selection could not be verified. No copy was exported.")
            return
        try:
            excluded = comparison_holdout_for_selection(review_examples, comparison_holdout_snapshot)
            selection = prepare_numeric_selection(
                model, review_examples, selected, excluded_ids=excluded,
                include_review=numeric_selection_review_choice.get(),
            )
            preview_text = format_numeric_selection_preview(selection)
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError) as error:
            status.set("The selected examples cannot be exported. " + str(error))
            return
        if not export_context_is_current(watch, context):
            status.set("The selected examples changed during preview. No copy was exported.")
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="Export selected examples",
            filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
            defaultextension=".zip", confirmoverwrite=False,
        )
        if not export_context_is_current(watch, context):
            status.set("The selected examples changed during file selection. No copy was exported.")
            return
        if not path:
            status.set("Export cancelled. No copy was saved.")
            return
        destination = Path(path)
        try:
            if destination.exists():
                status.set("That file already exists. Choose a new name.")
                return
            confirmed = confirm_scrolled_preview(
                tk, ttk, root, "Review selected numeric examples",
                f"Destination {destination.name}\n\n" + preview_text,
            )
            if confirmed is not True:
                status.set("Export cancelled. No copy was saved.")
                return
            if not export_context_is_current(watch, context) or destination.exists():
                status.set("The selection or destination changed. No copy was saved.")
                return
            save_package_preview(selection.package, destination)
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
            status.set("The copy could not be confirmed as saved. Check the chosen destination. The active model was preserved.")
            return
        verification = verify_exported_bytes(destination, selection.package.data)
        if verification != "verified":
            status.set("The writer returned, but the copy could not be verified. The output was left untouched.")
            return
        if not export_context_is_current(watch, context):
            status.set("The reviewed copy was saved and verified, but the current selection changed.")
            return
        status.set("The selected PlayStyle copy was saved and verified. The active model and strategy are unchanged.")

    @run_one_export_at_a_time
    def export_selected():
        nonlocal model_source
        import hashlib
        from pathlib import Path

        try:
            selected_visual_snapshot = visual_project_export_snapshot(
                visual_projects,
                visual_export_tree.selection() if visual_export_tree is not None else (),
            )
        except ValueError:
            status.set("Visual project selection is invalid; no files were saved.")
            return
        selected_visual_names = tuple(name for name, _rows in selected_visual_snapshot)
        visual_groups = tuple(rows for _name, rows in selected_visual_snapshot)
        wants_play_style = bool(export_training.get() or export_model.get())
        include_play_style = bool(wants_play_style and model is not None and model.ready)
        include_review = bool(export_review_provenance.get())
        wants_package = bool(wants_play_style or selected_visual_snapshot)
        wants_log = bool(export_log.get())
        if include_review and not include_play_style:
            status.set("Round status and AI mode require a selected, trained PlayStyle. Clear the option or select a trained model.")
            return
        if include_review and not any(
                item.round_completed is not None or item.ai_mode in ("local", "cloud")
                for item in review_examples):
            status.set("No recorded round status or AI mode is available. Clear the option to export the ordinary ZIP.")
            return
        if not wants_package and not wants_log:
            status.set("Select at least one export type.")
            return
        if wants_package and not include_play_style and not selected_visual_snapshot:
            status.set("Learning data and the KNN model share one ZIP; load or train a supported model first.")
            return
        if (include_play_style and imitation_strategy.get() == "Temporal"
                and temporal_policy is None):
            status.set("Temporal remains selected but unavailable. No fallback package was prepared.")
            return
        if wants_log and not (log_lines or ai_reviews.records):
            status.set("There is no monitor or AI review activity to export.")
            return

        data_watch = {
            "watch_model": wants_play_style,
            "require_model_alignment": include_play_style,
            "watch_visual_tree": bool(selected_visual_snapshot),
            "watch_examples": wants_play_style,
            "watch_export_options": True,
            "watch_pending_teach": wants_play_style,
            "watch_strategy": include_play_style,
        }
        before_preflight = capture_export_context(**data_watch)
        if before_preflight is None:
            status.set("The selected learning or visual data could not be validated; no file was exported.")
            return
        if not prepare_learning_file_dialog():
            return
        if not export_context_is_current(data_watch, before_preflight):
            status.set("Learning data or export choices changed while capture was stopped; no file was exported.")
            return

        log_entries_snapshot = tuple(log_lines) if wants_log else ()
        log_reviews_snapshot = tuple(ai_reviews.records) if wants_log else ()
        log_secret_snapshot = tuple(current_configured_secrets()) if wants_log else ()
        log_bytes = None
        log_preview = ""
        if wants_log:
            try:
                log_bytes = prepare_monitor_log_bytes(
                    log_entries_snapshot, log_reviews_snapshot,
                    configured_secrets=log_secret_snapshot,
                )
                log_preview = (
                    f"Selected output: operation/review log (.json) · "
                    f"{len(log_entries_snapshot)} status event(s) · "
                    f"{len(log_reviews_snapshot)} review record(s) · "
                    f"{len(log_bytes):,} bytes · SHA-256 {hashlib.sha256(log_bytes).hexdigest()}.\n"
                    "This is separate from the learning ZIP and contains only the frozen entries above."
                )
            except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
                status.set("Operation log preview failed; no files were saved. Check the selected log data and try again.")
                return

        log_watch = dict(data_watch, watch_log=wants_log)
        data_context = capture_export_context(**data_watch)
        context = capture_export_context(**log_watch)
        if data_context is None or context is None:
            status.set("The selected export state is not valid; no files were saved.")
            return

        package_plan = None
        package_review = ""
        sample_sources = ()
        category = "unknown"
        temporal_indices = ()
        selected_temporal_policy = None
        known_interrupted = 0
        known_round_flags = 0
        contains_ai_rows = False
        if wants_package:
            try:
                if include_play_style:
                    ready, recorded_rows, trained_rows = learning_model_row_snapshot(model)
                    if (ready is not True
                            or not learning_export_rows_align(
                                recorded_rows, trained_rows, review_examples,
                            )):
                        raise ValueError("Recorded, trained and reviewed rows do not align")
                    sample_sources = tuple(item.source_category for item in review_examples)
                    if len(sample_sources) != model.sample_count:
                        raise ValueError("Sample provenance does not match the model rows")
                    category = aggregate_source_categories(sample_sources)
                    contains_ai_rows = "reviewed_ai_annotation" in sample_sources
                    known_interrupted = sum(
                        item.round_completed is False
                        and item.source_category != "reviewed_ai_annotation"
                        for item in review_examples
                    )
                    known_round_flags = sum(
                        item.round_completed is not None
                        and item.source_category != "reviewed_ai_annotation"
                        for item in review_examples
                    )
                    if imitation_strategy.get() == "Temporal":
                        selected_temporal_policy = temporal_policy
                        checkpoint = temporal_policy.to_dict()
                        temporal_indices = temporal_export_mapping(
                            checkpoint, trained_rows, review_examples,
                        )
                        if temporal_indices is None or not temporal_indices:
                            raise ValueError("Temporal checkpoint rows or ordering do not match reviewed provenance")
                    else:
                        temporal_indices = ()

                if visual_groups:
                    selected_model = model if include_play_style else None
                    if len(visual_groups) == 1:
                        package_plan = prepare_learning_bundle_preview(
                            selected_model, source_category=category,
                            consent_scope="this_local_export_only",
                            sample_sources=sample_sources,
                            temporal_policy=selected_temporal_policy,
                            temporal_indices=temporal_indices,
                            visual_examples=visual_groups[0],
                        )
                    else:
                        package_plan = prepare_multi_visual_bundle_preview(
                            selected_model, source_category=category,
                            consent_scope="this_local_export_only",
                            sample_sources=sample_sources,
                            temporal_policy=selected_temporal_policy,
                            temporal_indices=temporal_indices,
                            visual_projects=tuple(
                                visual_examples_to_dict(rows) for rows in visual_groups
                            ),
                        )
                    package_review = format_visual_bundle_preview(
                        package_plan,
                        visual_groups if len(visual_groups) > 1 else visual_groups[0],
                        configured_secrets=current_configured_secrets(),
                    )
                    if not include_play_style and wants_play_style:
                        package_review += (
                            "\n\nThe selected ZIP contains only the reviewed visual projects; "
                            "no trained PlayStyle model was included."
                        )
                else:
                    if not include_play_style:
                        raise ValueError("No trained numeric model was selected")
                    if (include_review or imitation_strategy.get() == "Temporal"
                            or sample_sources_require_v5(sample_sources)):
                        package_plan = prepare_package_preview(
                            model, source_category=category,
                            consent_scope="this_local_export_only",
                            temporal_policy=selected_temporal_policy,
                            sample_sources=sample_sources,
                            temporal_indices=temporal_indices,
                        )
                    else:
                        package_plan = prepare_package_preview(
                            model, source_category=category,
                            consent_scope="this_local_export_only",
                        )
                    package_review = format_package_preview(package_plan)
                if include_review:
                    package_plan = prepare_review_provenance_preview(package_plan, review_examples)
                    if visual_groups:
                        package_review = format_visual_bundle_preview(
                            package_plan,
                            visual_groups if len(visual_groups) > 1 else visual_groups[0],
                            configured_secrets=current_configured_secrets(),
                        )
                    else:
                        package_review = format_package_preview(package_plan)
            except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
                status.set("Learning ZIP preview failed; no files were saved. Recorded, trained and reviewed rows must match.")
                return

            if include_play_style:
                package_review += (
                    "\n\nSelected output: learning ZIP (.zip). The current ZIP format keeps the trained "
                    "model and numeric learning rows together; they cannot be separated. "
                    "Pending or unreviewed Teach rows are excluded and must be reviewed separately."
                )
                if known_round_flags and not include_review:
                    package_review += (
                        f"\nKnown Teach round-status rows: {known_round_flags} "
                        f"({known_interrupted} known interrupted). ZIP versions 1–7 do not store each "
                        "row's round-completion flag; completion status is unknown after reload."
                    )
                if contains_ai_rows and not include_review:
                    package_review += (
                        "\nReviewed AI annotations retain their source category in an ordinary learning ZIP, "
                        "but their local/cloud mode reloads as unknown. Use Learning data > Preview and export "
                        "comparison set to preserve known modes for comparison; that file does not save a model."
                    )
            if log_bytes is not None:
                package_review += (
                    "\n\nA separate operation/review log (.json) is also selected. It may contain "
                    "timestamps, status, selected rectangle coordinates, model names, and review reasons. "
                    "Inspect it before sharing; it is not part of the learning ZIP.\n" + log_preview
                )
        elif log_bytes is not None:
            package_review = (
                "Save only the separate local operation/review log (.json)? It may contain timestamps, "
                "status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing.\n\n"
                + log_preview
            )

        if not export_context_is_current(log_watch, context):
            status.set("The selected export content changed during preview; no files were saved.")
            return
        package_data = getattr(package_plan, "data", None) if package_plan is not None else None
        if package_plan is not None and (
                type(package_data) is not bytes
                or type(package_plan.size_bytes) is not int
                or len(package_data) != package_plan.size_bytes
                or hashlib.sha256(package_data).hexdigest() != package_plan.sha256):
            status.set("The prepared learning ZIP did not match its displayed preview; no files were saved.")
            return
        package_sample_count = len(sample_sources) if include_play_style else 0

        package_path = None
        log_path = None
        if wants_package:
            selected = filedialog.asksaveasfilename(
                parent=root, title="Export selected learning data",
                filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
                defaultextension=".zip", confirmoverwrite=False,
            )
            if not export_context_is_current(log_watch, context):
                status.set("The selected learning data or workspace changed after ZIP path selection; no files were saved.")
                return
            if not selected:
                status.set("Learning ZIP path selection was cancelled; no files were saved.")
                return
            package_path = Path(selected)
        if wants_log:
            selected = filedialog.asksaveasfilename(
                parent=root, title="Export monitor operation and review log",
                filetypes=[("JSON", "*.json")], defaultextension=".json",
                confirmoverwrite=False,
            )
            if not export_context_is_current(log_watch, context):
                status.set("The selected export data or workspace changed after JSON path selection; no files were saved.")
                return
            if not selected:
                status.set("The JSON log path was cancelled; neither selected file was written. Choose both paths again to continue.")
                return
            log_path = Path(selected)

        try:
            requested_paths = [
                path.resolve() for path in (package_path, log_path) if path is not None
            ]
        except (OSError, RuntimeError):
            status.set("An export destination could not be validated; no files were saved.")
            return
        if len(set(requested_paths)) != len(requested_paths):
            status.set("Choose separate paths for the ZIP and JSON log; no files were saved.")
            return
        if any(path.exists() for path in requested_paths):
            status.set("An export path already exists. Choose new names; existing files were preserved.")
            return

        if package_path is not None:
            package_review = (
                f"Destination: {package_path.name} (.zip)\n\n" + package_review
            )
        if log_path is not None and package_path is None:
            package_review = f"Destination: {log_path.name} (.json)\n\n" + package_review
        elif log_path is not None:
            package_review += f"\nSelected JSON destination: {log_path.name} (.json)."
        if not export_context_is_current(log_watch, context):
            status.set("The selected export data or workspace changed before confirmation; no files were saved.")
            return
        if (package_plan is not None and package_plan.manifest.get("version") in (7, 8)):
            confirmed = confirm_scrolled_preview(
                tk, ttk, root,
                "Review v8 learning export" if package_plan.manifest["version"] == 8
                else "Review multi-project learning export", package_review,
            )
        else:
            confirmed = messagebox.askokcancel(
                "Review local export", package_review, parent=root,
            )
        if not export_context_is_current(log_watch, context):
            status.set("The selected export data, review ledger, or workspace changed during confirmation; no files were saved.")
            return
        if confirmed is not True:
            status.set("Export cancelled. No files were saved.")
            return

        if package_path is not None and _contains_configured_secret(
                [row.confirmed_label for rows in visual_groups for row in rows],
                current_configured_secrets()):
            status.set("A visual label matches configured sensitive data; no files were saved.")
            return

        def log_snapshot_is_current():
            if log_bytes is None:
                return True
            try:
                current = prepare_monitor_log_bytes(
                    log_entries_snapshot, log_reviews_snapshot,
                    configured_secrets=current_configured_secrets(),
                )
            except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
                return False
            return current == log_bytes

        if (not export_context_is_current(log_watch, context)
                or not log_snapshot_is_current()):
            status.set("The confirmed export snapshot is stale or sensitive values changed; no files were saved.")
            return

        package_writer_returned = False
        package_verified = False
        log_writer_returned = False
        log_verified = False
        failure_status = None
        try:
            if package_path is not None:
                if (not export_context_is_current(log_watch, context)
                        or Path(package_path).exists()):
                    raise ValueError("The selected package destination or data changed before writing")
                save_package_preview(package_plan, package_path)
                package_writer_returned = True
                package_readback = verify_exported_bytes(package_path, package_data)
                if package_readback == "mismatch":
                    failure_status = "The learning ZIP writer returned, but its output did not match the reviewed bytes. The JSON log was not written; the ZIP output was left untouched."
                elif package_readback == "unreadable":
                    failure_status = "The learning ZIP writer returned, but its output could not be read back. The JSON log was not written; the ZIP output was left untouched."
                else:
                    package_verified = True
                    if not export_context_is_current(data_watch, data_context):
                        failure_status = "The confirmed learning ZIP was byte-verified, but learning data changed during writing; the JSON log and model provenance were not updated."
            if (failure_status is None and log_path is not None):
                if (not export_context_is_current(log_watch, context)
                        or not log_snapshot_is_current()):
                    failure_status = (
                        "The learning ZIP was saved and byte-verified, but the JSON log was not written because its confirmed snapshot changed."
                        if package_verified else
                        "The confirmed JSON log snapshot changed before writing; no file was written."
                    )
                elif Path(log_path).exists():
                    failure_status = (
                        "The learning ZIP was saved and byte-verified. The JSON log destination already exists; the existing file was preserved."
                        if package_verified else
                        "The JSON log destination already exists; the existing file was preserved."
                    )
                else:
                    write_verified_exclusive(log_path, log_bytes)
                    log_writer_returned = True
                    log_readback = verify_exported_bytes(log_path, log_bytes)
                    if log_readback == "mismatch":
                        failure_status = (
                            "The learning ZIP was saved and byte-verified. The JSON log writer returned, but its output "
                            "did not match the reviewed bytes; the log output was left untouched."
                            if package_verified else
                            "The JSON log writer returned, but its output did not match the reviewed bytes; the output was left untouched."
                        )
                    elif log_readback == "unreadable":
                        failure_status = (
                            "The learning ZIP was saved and byte-verified. The JSON log writer returned, but its output "
                            "could not be read back; both outputs were left in place."
                            if package_verified else
                            "The JSON log writer returned, but its output could not be read back; the output was left untouched."
                        )
                    else:
                        log_verified = True
                        if (not export_context_is_current(log_watch, context)
                                or not log_snapshot_is_current()):
                            failure_status = (
                                "The JSON log was byte-verified from the reviewed snapshot, but live log or export state "
                                "changed during writing. No output was removed."
                            )
        except FileExistsError:
            failure_status = (
                "The learning ZIP was saved and byte-verified. The JSON log was not added because its destination already exists; existing files were preserved."
                if package_verified and log_path is not None else
                "An export path already exists; existing files were preserved."
            )
        except (OSError, ValueError, TypeError, RuntimeError, MemoryError):
            if package_verified and log_path is not None and not log_writer_returned:
                failure_status = "The learning ZIP was saved and byte-verified. The JSON log writer did not return successfully; no rollback was attempted, and its selected destination was left as found."
            elif package_writer_returned and not package_verified:
                failure_status = "The learning ZIP writer returned, but its output could not be verified. The JSON log was not written; the output was left untouched."
            elif log_writer_returned and not log_verified:
                failure_status = (
                    "The learning ZIP was saved and byte-verified. The JSON log writer returned, but its output could not be verified; both outputs were left in place."
                    if package_verified else
                    "The JSON log writer returned, but its output could not be verified; the output was left untouched."
                )
            else:
                failure_status = "Export failed; in-memory data remains available. No output was removed."

        package_state_current = (
            package_verified and export_context_is_current(data_watch, data_context)
        )
        if package_state_current:
            if include_play_style:
                model_source = str(package_path)
            record_recent_project(package_path, package_sample_count)
        elif package_verified:
            if failure_status is None:
                failure_status = "The learning ZIP was byte-verified, but live learning data changed during writing; model provenance and recent-project status were not updated."
            elif "provenance" not in failure_status.casefold():
                failure_status += " Model provenance and recent-project status were not updated."

        if failure_status is not None:
            status.set(failure_status)
        else:
            saved = []
            if package_verified:
                saved.append("learning ZIP")
            if log_verified:
                saved.append("operation/review log")
            status.set("Saved new " + " and ".join(saved) + ". Each file contains only its confirmed snapshot.")
        update_ai_buttons()

    def check():
        if active_page not in ("monitor", "ai_assist"):
            return
        if target is not None or frame is not None:
            if not _current_visual_source_is_current(target, source_label):
                clear("ShadowPlayer lost foreground focus or the selected source changed; scope was cleared.")
                return
        check_location_preview()

    scope_check_loop = ScopeCheckLoop(
        root.after, root.after_cancel,
        lambda: active_page in ("monitor", "ai_assist"), check,
    )

    def game_policy_changed(updated, reason):
        nonlocal model, model_source, model_source_category
        nonlocal temporal_policy, temporal_runtime_policy, review_examples
        model = updated
        if reason == "teach_reset":
            model_source = None
            model_source_category = "unknown"
            temporal_policy = None
            temporal_runtime_policy = None
            review_examples = ()
            render_review_examples()
        elif reason == "teach_trained":
            model_source = "Unsaved in-app Teach demonstration"
        elif reason == "teach_untrained":
            model_source = "Unsaved in-app Teach demonstration that is not trained" if updated.sample_count else None
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        refresh_learning_summary()
        update_ai_buttons()
        invalidate_teach_round_state(
            "The active Teach policy changed. Pending supplement plans and undo were invalidated."
        )

    def game_quality_changed(summary):
        if ai_controller_sync_active[0]:
            if summary == ai_controller_sync_quality[0]:
                return
            ai_controller_sync_failed[0] = True
            return
        if is_teach_policy_quality_mirror(
                teach_round_policy_sync[0], summary, getattr(model, "teach_quality", None)):
            return
        if (teach_round_policy_sync[0]
                and ai_controller_sync_quality[0] is not None
                and summary == ai_controller_sync_quality[0]):
            return
        if teach_round_active:
            stop_active_teach_supplement(
                "Teach quality changed outside the supplement transaction; the active supplement was stopped."
            )
        model.teach_quality = summary
        invalidate_teach_round_state(
            "Teach quality metadata changed. Pending supplement plans and undo were invalidated."
        )
        refresh_learning_summary()

    def region():
        from shadowplayer_worker.perception.region_preview import select_region

        nonlocal region_selection_token, region_selection_cancel
        clear()
        picker.set("")
        try:
            region_dpi_window = root.winfo_id()
        except Exception:
            status.set("The primary display geometry could not be verified. Select again.")
            return
        if type(region_dpi_window) is not int or region_dpi_window <= 0:
            status.set("The primary display geometry could not be verified. Select again.")
            return
        selection_generation = visual_scope_generation
        selection_page = active_page
        try:
            expected_primary_size = api.primary_size()
        except Exception:
            if (visual_scope_generation == selection_generation
                    and active_page == selection_page == "monitor"
                    and frame is None and target is None and source_label is None):
                status.set("The primary display geometry could not be verified. Select again.")
            return
        if (not isinstance(expected_primary_size, tuple)
                or len(expected_primary_size) != 2
                or any(type(value) is not int or value <= 0
                       for value in expected_primary_size)):
            if (visual_scope_generation == selection_generation
                    and active_page == selection_page == "monitor"
                    and frame is None and target is None and source_label is None):
                status.set("The primary display geometry could not be verified. Select again.")
            return
        if (visual_scope_generation != selection_generation
                or active_page != selection_page
                or frame is not None or target is not None or source_label is not None):
            return
        selection_token = object()
        region_selection_token = selection_token
        region_geometry_capture = [None, None]

        class DisplayGeometryCapture:
            def __init__(self, wrapped, capture):
                self._wrapped = wrapped
                self._capture = capture

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def display_geometry(self, dpi_window):
                geometry = self._wrapped.display_geometry(dpi_window)
                if self._capture[0] is None:
                    self._capture[0] = geometry
                    self._capture[1] = dpi_window
                return geometry

        selector_api = DisplayGeometryCapture(api, region_geometry_capture)

        def is_current(candidate):
            return (
                candidate is selection_token
                and region_selection_token is selection_token
                and visual_scope_generation == selection_generation
                and active_page == selection_page == "monitor"
                and frame is None and target is None and source_label is None
            )

        def close_untransferred(image):
            release_region_delivery_image(region_delivery_images, image, frame)

        def receive(image, area, candidate):
            nonlocal frame, target, source_label, source_rect, source_size, crop_mode, frame_timestamp
            nonlocal visual_scope_generation, visual_scope_mode, visual_frame_id
            nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
            nonlocal visual_region_frame_id, visual_region_generation, visual_region_mode
            nonlocal visual_scope_display_geometry
            nonlocal photo
            if not is_current(candidate):
                return False
            try:
                primary_size = api.primary_size()
                expected_geometry, geometry_window = region_geometry_capture
                if (primary_size != expected_primary_size
                        or expected_geometry is None or geometry_window is None
                        or not primary_display_scope_is_current(
                            api, region_dpi_window, expected_geometry, expected_primary_size,
                        )
                        or not is_current(candidate)
                        or not isinstance(area, tuple) or len(area) != 4
                        or any(type(value) is not int for value in area)
                        or image.size != (area[2] - area[0], area[3] - area[1])
                        or not (0 <= area[0] < area[2] <= expected_primary_size[0]
                                and 0 <= area[1] < area[3] <= expected_primary_size[1])):
                    return False
            except Exception:
                return False

            def provisional_current():
                return (
                    candidate is selection_token
                    and region_selection_token is selection_token
                    and visual_scope_generation == selection_generation + 1
                    and active_page == selection_page == "monitor"
                    and frame is image and target is None
                    and source_label == "Primary display selection"
                    and source_rect == area and source_size == expected_primary_size
                    and visual_scope_mode == "one_shot_region"
                )

            def provisional_image_is_owned():
                return (
                    frame is image and target is None
                    and source_label == "Primary display selection"
                    and source_rect == area and source_size == expected_primary_size
                    and visual_scope_generation == selection_generation + 1
                    and visual_scope_mode == "one_shot_region"
                )

            staged_previous = [None]
            staged_previous_dpi_window = [None]

            def stage():
                nonlocal frame, target, source_label, source_rect, source_size, crop_mode
                nonlocal frame_timestamp, visual_scope_generation, visual_scope_mode, visual_frame_id
                nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
                nonlocal visual_region_frame_id, visual_region_generation, visual_region_mode
                nonlocal visual_scope_display_geometry
                staged_previous_dpi_window[0] = primary_display_dpi_window[0]
                new_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
                new_time_origin = monotonic()
                previous = (
                    frame, target, photo, source_label, source_rect, source_size, crop_mode,
                    frame_timestamp, visual_scope_generation, visual_scope_mode, visual_frame_id,
                    visual_scope_time_origin, visual_frame_captured_at_ms,
                    visual_region_frame_id, visual_region_generation, visual_region_mode,
                    visual_scope_display_geometry,
                )
                staged_previous[0] = previous
                region_delivery_images[id(image)] = [image, False]
                frame = image
                frame_timestamp = new_timestamp
                target = None
                source_label = "Primary display selection"
                source_rect = area
                source_size = primary_size
                crop_mode = False
                clear_scene_history()
                visual_scope_generation += 1
                visual_scope_mode = "one_shot_region"
                visual_frame_id += 1
                visual_scope_time_origin = new_time_origin
                visual_frame_captured_at_ms = 0
                visual_region_frame_id = None
                visual_region_generation = None
                visual_region_mode = False
                visual_scope_display_geometry = expected_geometry
                primary_display_dpi_window[0] = region_dpi_window
                return previous

            def rollback(previous):
                nonlocal frame, target, photo, source_label, source_rect, source_size, crop_mode
                nonlocal frame_timestamp, visual_scope_generation, visual_scope_mode, visual_frame_id
                nonlocal visual_scope_time_origin, visual_frame_captured_at_ms
                nonlocal visual_region_frame_id, visual_region_generation, visual_region_mode
                nonlocal visual_scope_display_geometry
                (frame, target, photo, source_label, source_rect, source_size, crop_mode,
                 frame_timestamp, visual_scope_generation, visual_scope_mode, visual_frame_id,
                 visual_scope_time_origin, visual_frame_captured_at_ms,
                 visual_region_frame_id, visual_region_generation, visual_region_mode,
                 visual_scope_display_geometry) = previous
                primary_display_dpi_window[0] = staged_previous_dpi_window[0]
                try:
                    canvas.delete("all")
                    update_monitor_buttons()
                except Exception:
                    pass

            def publish_status():
                status.set(
                    f"Primary display {area} is authorized as one retained image. "
                    "Select one visible teaching region for at most one example, or choose a 480x300 crop for analysis."
                )

            def verify_display_size():
                if (not primary_display_scope_is_current(
                            api, region_dpi_window, region_geometry_capture[0],
                            expected_primary_size,
                        )
                        or not provisional_current()):
                    raise PermissionError("Primary display selection is no longer current")

            def verify_final_display_size():
                if (not provisional_current()
                        or not primary_display_scope_is_current(
                            api, region_dpi_window, region_geometry_capture[0],
                            expected_primary_size,
                        )):
                    raise PermissionError("Primary display selection changed before it could be kept")

            if not run_region_selection_ui_transaction(
                    stage, provisional_current,
                    (show, publish_status, update_monitor_buttons,
                     verify_display_size, verify_final_display_size), rollback):
                previous = staged_previous[0]
                if previous is not None and provisional_image_is_owned():
                    rollback(previous)
                return False
            region_delivery_images.pop(id(image), None)
            return True

        def selection_finished(candidate, accepted, message):
            nonlocal region_selection_token, region_selection_cancel
            if candidate is not region_selection_token:
                return
            region_selection_token = None
            region_selection_cancel = None
            if (not accepted and message and active_page == selection_page
                    and visual_scope_generation == selection_generation):
                try:
                    status.set(message)
                except Exception:
                    pass

        try:
            cancel_selection = select_region(
                root, selector_api, receive, status,
                selection_token=selection_token,
                is_current=is_current,
                on_finished=selection_finished,
                close_image=close_untransferred,
                expected_primary_size=expected_primary_size,
            )
        except Exception:
            cancel_pending_region_selection()
            status.set("The primary display region could not be verified. Select again.")
            return
        if region_selection_token is selection_token:
            region_selection_cancel = cancel_selection

    if region_enabled and not ui_test_screen2:
        ttk.Button(toolbar_top, text="Allow one screen region…", command=region).pack(side="left", padx=4)
        ttk.Label(toolbar_top, text="A selected region can contain overlapping windows.").pack(side="left", padx=4)
    for label, command in (("Mask next drag", begin_mask_selection),
                           ("Stop and re-select to clear masks", clear_exclusion_masks),
                           ("Select 480x300 crop", select_fixed_crop),
                           ("Analyze Signal Catch", analyze)):
        ttk.Button(toolbar_top, text=label, command=command).pack(side="left", padx=4)
    for label, command in (("Apply x/y crop", select_crop_offsets),
                           ("Load local learning ZIP…", load_model), ("Clear (Esc)", clear)):
        ttk.Button(toolbar_bottom, text=label, command=command).pack(side="left", padx=4)
    teach_options = {
        "embedded_mode": "Teach",
        "navigate_to_page": show_page,
        "policy_changed": game_policy_changed,
        "quality_changed": game_quality_changed,
        "demonstration_changed": game_demonstration_changed,
    }
    if callable_accepts_keyword(create_embedded_play, "supplement_finished"):
        teach_options["supplement_finished"] = receive_teach_supplement

    teach_scroll_host = ttk.Frame(
        feature_page_content["teach"], style="Shell.TFrame",
    )
    teach_scroll_host.pack(fill="both", expand=True)
    teach_scroll_host.columnconfigure(0, weight=1)
    teach_scroll_host.rowconfigure(0, weight=1)
    teach_scroll_canvas = tk.Canvas(
        teach_scroll_host, highlightthickness=0, bd=0, takefocus=False,
    )
    teach_scroll_canvas.grid(row=0, column=0, sticky="nsew")
    teach_scroll_vertical = ttk.Scrollbar(
        teach_scroll_host, orient="vertical", command=teach_scroll_canvas.yview,
    )
    teach_scroll_vertical.grid(row=0, column=1, sticky="ns")
    teach_scroll_horizontal = ttk.Scrollbar(
        teach_scroll_host, orient="horizontal", command=teach_scroll_canvas.xview,
    )
    teach_scroll_horizontal.grid(row=1, column=0, sticky="ew")
    teach_scroll_canvas.configure(
        xscrollcommand=teach_scroll_horizontal.set,
        yscrollcommand=teach_scroll_vertical.set,
    )
    teach_scroll_content = ttk.Frame(teach_scroll_canvas, style="Panel.TFrame")
    teach_scroll_window = teach_scroll_canvas.create_window(
        (0, 0), window=teach_scroll_content, anchor="nw",
    )
    teach_scroll_window_width = [0]
    teach_scroll_wraplength = [0]
    teach_scroll_resizing = [False]

    def update_teach_scroll_region(_event=None):
        try:
            bounds = teach_scroll_canvas.bbox("all")
            if bounds is not None:
                width = max(teach_scroll_canvas.winfo_width(), bounds[2])
                height = max(teach_scroll_canvas.winfo_height(), bounds[3])
                teach_scroll_canvas.configure(scrollregion=(0, 0, width, height))
        except (AttributeError, tk.TclError):
            return

    def resize_teach_scroll_viewport(event):
        if teach_scroll_resizing[0]:
            return
        teach_scroll_resizing[0] = True
        try:
            width = max(1, event.width)
            wraplength = max(160, width - 48)
            if teach_scroll_wraplength[0] != wraplength:
                pending = list(teach_scroll_content.winfo_children())
                while pending:
                    widget = pending.pop()
                    try:
                        if widget.winfo_class() in {"Label", "TLabel"}:
                            widget.configure(wraplength=wraplength)
                        pending.extend(widget.winfo_children())
                    except (AttributeError, tk.TclError):
                        continue
                teach_scroll_wraplength[0] = wraplength
            teach_scroll_content.update_idletasks()
            content_width = max(width, teach_scroll_content.winfo_reqwidth())
            if teach_scroll_window_width[0] != content_width:
                teach_scroll_canvas.itemconfigure(
                    teach_scroll_window, width=content_width,
                )
                teach_scroll_window_width[0] = content_width
            update_teach_scroll_region()
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return
        finally:
            teach_scroll_resizing[0] = False

    def reveal_teach_scroll_focus(event):
        try:
            canvas_left = teach_scroll_canvas.winfo_rootx()
            canvas_top = teach_scroll_canvas.winfo_rooty()
            canvas_right = canvas_left + teach_scroll_canvas.winfo_width()
            canvas_bottom = canvas_top + teach_scroll_canvas.winfo_height()
            focused_left = event.widget.winfo_rootx()
            focused_top = event.widget.winfo_rooty()
            focused_right = focused_left + max(1, event.widget.winfo_width())
            focused_bottom = focused_top + max(1, event.widget.winfo_height())
            bounds = teach_scroll_canvas.bbox("all")
            if bounds is None:
                return
            total_width = max(1, bounds[2] - bounds[0])
            total_height = max(1, bounds[3] - bounds[1])
            current_x = teach_scroll_canvas.xview()[0]
            current_y = teach_scroll_canvas.yview()[0]
            if focused_left < canvas_left:
                current_x -= (canvas_left - focused_left) / total_width
            elif focused_right > canvas_right:
                current_x += (focused_right - canvas_right) / total_width
            if focused_top < canvas_top:
                current_y -= (canvas_top - focused_top) / total_height
            elif focused_bottom > canvas_bottom:
                current_y += (focused_bottom - canvas_bottom) / total_height
            teach_scroll_canvas.xview_moveto(min(1.0, max(0.0, current_x)))
            teach_scroll_canvas.yview_moveto(min(1.0, max(0.0, current_y)))
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return

    def bind_teach_scroll_focus_widgets(widget):
        try:
            children = widget.winfo_children()
        except (AttributeError, tk.TclError):
            return
        for child in children:
            try:
                child.bind("<FocusIn>", reveal_teach_scroll_focus, add="+")
            except (AttributeError, tk.TclError):
                pass
            bind_teach_scroll_focus_widgets(child)

    teach_controller = create_embedded_play(
        teach_scroll_content, model, **teach_options,
    )
    teach_supplement_panel = ttk.Frame(
        teach_scroll_content, style="Panel.TFrame", padding=(8, 5),
    )
    teach_supplement_panel.pack(side="bottom", fill="x", padx=14, pady=(0, 8))
    ttk.Label(
        teach_supplement_panel, text="SUPPLEMENTARY TEACH · THE ACTIVE MODEL IS KEPT UNTIL CONFIRMATION",
        style="Section.TLabel",
    ).pack(anchor="w")
    ttk.Label(
        teach_supplement_panel, textvariable=teach_supplement_summary,
        wraplength=1050, justify="left",
    ).pack(anchor="w", pady=(2, 3))
    supplement_actions = ttk.Frame(teach_supplement_panel, style="Panel.TFrame")
    supplement_actions.pack(fill="x")
    teach_supplement_start_button = ttk.Button(
        supplement_actions, text="Start supplementary Teach…",
        command=lambda: start_teach_supplement(), state="disabled",
    )
    teach_supplement_start_button.pack(side="left", padx=(0, 5))
    teach_supplement_review_button = ttk.Button(
        supplement_actions, text="Review pending round…",
        command=lambda: show_teach_supplement_review(), state="disabled",
    )
    teach_supplement_review_button.pack(side="left", padx=5)
    teach_supplement_undo_button = ttk.Button(
        supplement_actions, text="Undo latest supplement…",
        command=lambda: undo_last_teach_supplement(), state="disabled",
    )
    teach_supplement_undo_button.pack(side="left", padx=5)
    ttk.Label(
        teach_supplement_panel, textvariable=teach_round_status,
        wraplength=1050, justify="left",
    ).pack(anchor="w", pady=(3, 0))
    if not callable(getattr(teach_controller, "start_supplement", None)):
        teach_round_status.set(
            "Supplementary Teach is unavailable in this build. The existing one-round Teach remains unchanged."
        )
    teach_scroll_canvas.bind("<Configure>", resize_teach_scroll_viewport)
    teach_scroll_content.bind("<Configure>", update_teach_scroll_region)
    bind_teach_scroll_focus_widgets(teach_scroll_content)
    update_teach_supplement_controls()
    imitate_controller = create_embedded_play(
        imitate_game_host, model, embedded_mode="Imitation",
        policy_changed=game_policy_changed, navigate_to_page=show_page,
        round_stopped=source_policy_round_stopped,
    )
    bind_imitate_game_focus_widgets(imitate_game_host)
    source_policy_category.bind("<<ComboboxSelected>>", source_policy_category_changed)
    def export_selection_changed(*_args):
        export_review_epoch[0] += 1
        update_export_button()

    for selection_var in (export_training, export_model, export_log, export_review_provenance):
        selection_var.trace_add("write", export_selection_changed)
    def export_strategy_changed(*_args):
        numeric_selection_epoch[0] += 1
        if export_review_provenance.get():
            export_review_epoch[0] += 1

    imitation_strategy.trace_add("write", export_strategy_changed)
    imitation_strategy.trace_add("write", source_policy_strategy_changed)
    visual_project_var.trace_add("write", clear_visual_evaluation)
    for variable in (*visual_source_vars.values(), visual_action_source):
        variable.trace_add("write", lambda *_args: clear_visual_prediction(
            "Action source settings changed. Preview the authorized region again."
        ))
    render_visual_examples()
    update_ai_buttons()
    update_monitor_buttons()
    picker.bind("<<ComboboxSelected>>", lambda _: clear("Select Allow selected window to preview it."))
    canvas.bind("<ButtonPress-1>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", finish)
    canvas.bind("<Motion>", drag)
    canvas.bind("<FocusIn>", visual_canvas_focus_in)
    canvas.bind("<FocusOut>", visual_canvas_focus_out)
    canvas.bind("<KeyPress>", visual_key_press)
    canvas.bind("<KeyRelease>", visual_key_release)
    visual_project_combo.bind("<<ComboboxSelected>>", visual_project_changed)
    visual_action_source_combo.bind(
        "<<ComboboxSelected>>", visual_action_source_changed, add="+",
    )
    screen_review_project_tree.bind(
        "<<TreeviewSelect>>", screen_review_selection_changed,
    )
    frame_search_label_combo.bind(
        "<<ComboboxSelected>>", frame_search_label_changed,
    )
    screen_review_confirmed.trace_add(
        "write", lambda *_args: update_screen_review_controls(),
    )
    def handle_escape(_event=None):
        if active_page == "teach" and teach_controller is not None:
            teach_controller.stop("Teach stopped with Esc; in-app observation memory was cleared.")
        elif active_page == "imitate" and imitate_controller is not None:
            imitate_controller.stop("Imitate stopped with Esc; in-app observation memory was cleared.")
        elif active_page in ("monitor", "ai_assist"):
            stop_active_practice("escape", close_window=True)
            clear("Escape stopped preview and cleared the selected scope.")
        return "break"

    def close_app(skip_unsaved=False):
        nonlocal comparison_poll_after, frame_search_shutdown
        if not skip_unsaved and not workspace_panel.confirm_pending_changes():
            return
        frame_search_shutdown = True
        clear_frame_search("Application closed. Search results were cleared.")
        clear_visual_evaluation()
        clear_source_policy(
            "The app is closing. The temporary source policy was removed.",
            clear_binding=True,
        )
        clear_historical_session(
            "The app is closing. Historical review data was cleared.", clear_binding=True,
        )
        stop_active_practice("close", close_window=True)
        close_teach_round_dialog()
        invalidate_comparison_view()
        if comparison_poll_after is not None:
            cancel_preview_poll(comparison_poll_after)
            comparison_poll_after = None
        scope_check_loop.stop()
        if teach_controller is not None:
            teach_controller.stop("Application closed; Teach session stopped.")
        if imitate_controller is not None:
            imitate_controller.stop("Application closed; Imitate session stopped.")
        clear("Application closed.")
        try:
            numeric_reading_opt_in.trace_remove("write", numeric_review_trace)
            scene_category_history_opt_in.trace_remove("write", scene_category_history_trace)
            vision_scope_reviewed.trace_remove("write", vision_review_trace)
        except tk.TclError:
            pass
        root.destroy()

    root.bind("<Escape>", handle_escape)
    root.bind("<FocusOut>", handle_focus_loss)
    def learning_tab_changed(_event):
        numeric_selection_epoch[0] += 1
        if export_review_provenance.get():
            export_review_epoch[0] += 1
        if learning_tabs.select() != str(visual_data_content):
            clear_visual_evaluation()
        if learning_tabs.select() != str(learning_content):
            clear_source_policy(
                "The Learning data tab changed. Run a new human holdout comparison before using a source policy.",
                clear_binding=True,
            )
            clear_historical_session(
                "The Learning data tab was left. Historical suggestions and comparison copies were cleared.",
                clear_binding=True,
            )
            invalidate_comparison_view()

    one_direction_action_panel = OneDirectionActionPanel(
        WindowActionGate(clock=monotonic), Win32WindowActionAdapter(api),
        context_provider=current_one_direction_context,
        keyboard_suggestion_provider=current_visual_keyboard_suggestion,
        revoke_capabilities=revoke_one_direction_capabilities,
        clear_observation=clear_one_direction_observation,
    )
    update_one_direction_controls()
    learning_tabs.bind("<<NotebookTabChanged>>", learning_tab_changed)
    root.protocol("WM_DELETE_WINDOW", close_app)
    show_home_section("overview")
    show_home_panel()
    show_page("home")
    if ui_test_screen2:
        root.update_idletasks()
        root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode02
