"""Local masked-image teaching project orchestration. OpenAI-Codex."""

# Signature: OpenAI-Codex_SourceCode03

from __future__ import annotations

from math import isfinite

from shadowplayer_worker.teaching.visual_teaching import (
    VisualTeachingModel, extract_masked_region_feature,
    visual_examples_from_dict, visual_examples_to_dict, visual_regions_match,
)
from shadowplayer_worker.teaching.visual_teaching_session import (
    VisualTeachingRecorder, select_unmasked_visual_region,
)


class VisualTeachingFrameLedger:
    """Bounded app-wide frame-consumption guard shared across region projects."""

    def __init__(self):
        self._highest_source_generation = 0
        self._highest_one_shot_generation = 0
        self._last_frame_id = 0

    def validate(self, source_generation, frame_id, scope_mode):
        if type(source_generation) is not int or source_generation < 1:
            raise ValueError("Source generation must be a positive integer")
        if type(frame_id) is not int or frame_id < 1:
            raise ValueError("Frame token must be a positive integer")
        if scope_mode not in ("selected_window", "one_shot_region"):
            raise ValueError("Unknown visual source mode")
        if source_generation < self._highest_source_generation:
            raise PermissionError("A stale visual source generation cannot record examples")
        if frame_id <= self._last_frame_id:
            raise PermissionError("This authorized frame was already used by a visual project")
        if (scope_mode == "one_shot_region"
                and source_generation <= self._highest_one_shot_generation):
            raise PermissionError("A one-shot source generation can provide only one visual example")

    def commit(self, source_generation, frame_id, scope_mode):
        self.validate(source_generation, frame_id, scope_mode)
        self._highest_source_generation = max(self._highest_source_generation, source_generation)
        self._last_frame_id = frame_id
        if scope_mode == "one_shot_region":
            self._highest_one_shot_generation = source_generation


_LEGACY_PREDICTION_SOURCE = object()
_MISSING_MOUSE_STRENGTH_PERCENT = object()


def format_visual_prediction(prediction) -> str:
    """Render only confirmed support and explicitly supported action labels."""
    if prediction is None:
        return "Unknown — the project has not reached the visual training threshold."
    status = getattr(prediction, "status", "unknown")
    support = getattr(prediction, "support_count", 0)
    distance = getattr(prediction, "distance", None)
    margin = getattr(prediction, "margin", None)
    action_reason = getattr(prediction, "action_reason", None)
    source = getattr(prediction, "action_source", None)
    source_name = {"keyboard": "Keyboard", "mouse": "Mouse manual marking",
                   "controller": "Controller"}.get(source, "No action source")
    source_detail = ""
    if action_reason is not None and source in ("keyboard", "mouse", "controller"):
        source_detail = (
            f"{source_name} · {getattr(prediction, 'action_support_count', 0)} same-source examples. "
        )
    if status != "supported":
        detail = f"{support} nearby example(s)"
        if distance is not None and margin is not None:
            detail += f" · distance {distance:.3f} · margin {margin:.3f}"
        action_detail = ("Action support requires a supported label. " if action_reason is not None else "")
        return (f"{status.title()} — no label or action was selected ({detail}). "
                f"{source_detail}{action_detail}No input was sent.")
    label = getattr(prediction, "confirmed_label", None)
    if type(label) is not str or not label:
        return "Unknown — the model returned no confirmed label."
    action = getattr(prediction, "action", None)
    action_support = getattr(prediction, "action_support_count", 0)
    if action is None or type(action_support) is not int or action_support < 2:
        action_text = {
            "source_not_selected": "Select an enabled action source to request action support.",
            "unsupported_source": "The selected action source is unsupported.",
            "insufficient_source_support": "This source needs two matching action examples.",
            "conflicting_action_directions": (
                "Conflicting action directions were demonstrated for this label. "
                "No control is suggested."
            ),
        }.get(action_reason, "No supported action label was demonstrated; no control is suggested.")
    elif isinstance(action, bool) or not isinstance(action, (int, float)):
        action_text = "The action label is invalid; no control is suggested."
    else:
        action = float(action)
        if not -1.0 <= action <= 1.0:
            action_text = "The action label is outside its supported range; no control is suggested."
        elif action == 0.0:
            action_text = "Explicit neutral action 0.000."
        else:
            direction = "left" if action < 0 else "right"
            action_text = f"Demonstrated {direction} action · strength {abs(action):.3f}."
    metrics = "support metrics unavailable"
    if (isinstance(distance, (int, float)) and not isinstance(distance, bool)
            and isinstance(margin, (int, float)) and not isinstance(margin, bool)):
        if isfinite(float(distance)) and isfinite(float(margin)):
            metrics = f"distance {float(distance):.3f} · margin {float(margin):.3f}"
    return (
        f"Supported label: {label} · {support} nearby example(s) · {metrics}. "
        f"{source_detail}{action_text} Suggestion only; no input was sent."
    )


def resolve_visual_action(source, selected_sources, active_actions):
    """Return one explicitly chosen action source, or a label-only row."""
    if type(source) is not str or source not in ("no_action", "keyboard", "mouse", "controller"):
        raise ValueError("Choose one supported visual action source")
    if not isinstance(selected_sources, (set, frozenset, tuple, list)):
        raise ValueError("Selected visual action sources are invalid")
    selected = frozenset(selected_sources)
    if any(type(item) is not str or item not in ("keyboard", "mouse", "controller")
           for item in selected):
        raise ValueError("Selected visual action sources are invalid")
    if not isinstance(active_actions, dict):
        raise ValueError("Visual action states are invalid")
    if source == "no_action":
        return None, "no_action"
    if source not in selected:
        raise PermissionError("The chosen action source is not selected for this session")
    if source not in active_actions or active_actions[source] is None:
        return None, "no_action"
    action = active_actions[source]
    if (isinstance(action, bool) or not isinstance(action, (int, float))
            or not isfinite(float(action)) or not -1.0 <= float(action) <= 1.0):
        raise ValueError("The selected visual action is invalid")
    return float(action), source


def preview_click_strength(point, displayed_size, frame_size, bounds, *, masks=()) -> int:
    """Map one in-preview click to signed strength inside a fully visible, unmasked region."""
    if (type(point) not in (tuple, list) or len(point) != 2
            or any(type(value) is not int for value in point)):
        raise ValueError("Preview point must contain two integer pixel coordinates")
    if (type(displayed_size) not in (tuple, list) or len(displayed_size) != 2
            or any(type(value) is not int for value in displayed_size)):
        raise ValueError("Displayed dimensions must be two positive integers")
    if (type(frame_size) not in (tuple, list) or len(frame_size) != 2
            or any(type(value) is not int for value in frame_size)):
        raise ValueError("Frame dimensions must be two positive integers")
    if (type(bounds) not in (tuple, list) or len(bounds) != 4
            or any(type(value) is not int for value in bounds)):
        raise ValueError("Teaching bounds must contain four integer pixel coordinates")
    if type(masks) not in (tuple, list) or len(masks) > 64:
        raise ValueError("Exclusion masks are invalid")
    if any(type(mask) not in (tuple, list) or len(mask) != 4
           or any(type(value) is not int for value in mask) for mask in masks):
        raise ValueError("Exclusion masks must contain integer pixel bounds")

    x, y = point
    display_width, display_height = displayed_size
    if (display_width < 1 or display_height < 1
            or display_width > 8192 or display_height > 8192
            or display_width * display_height > 16_000_000):
        raise ValueError("Displayed dimensions are outside the preview limit")
    frame_width, frame_height = frame_size
    try:
        select_unmasked_visual_region(frame_size, bounds, masks)
    except PermissionError:
        raise ValueError("Teaching bounds intersect an exclusion mask") from None

    left, top, right, bottom = bounds
    visible_left = (left * display_width + frame_width - 1) // frame_width
    visible_right = (right * display_width) // frame_width
    visible_top = (top * display_height + frame_height - 1) // frame_height
    visible_bottom = (bottom * display_height) // frame_height
    width = visible_right - visible_left
    if width < 3 or visible_bottom <= visible_top:
        raise ValueError("The preview does not show enough complete teaching pixels")
    if not (0 <= x < display_width and 0 <= y < display_height
            and visible_left <= x < visible_right
            and visible_top <= y < visible_bottom):
        raise ValueError("The click is outside the fully visible teaching bounds")

    position = x - visible_left
    if width % 2:
        center = width // 2
        if position == center:
            return 0
        if position < center:
            distance, span, sign = center - position, center, -1
        else:
            distance, span, sign = position - center, center, 1
    else:
        left_center = width // 2 - 1
        right_center = width // 2
        if position in (left_center, right_center):
            return 0
        if position < left_center:
            distance, span, sign = left_center - position, left_center, -1
        else:
            distance, span, sign = position - right_center, width - 1 - right_center, 1
    magnitude = max(1, (200 * distance + span) // (2 * span))
    return sign * magnitude


class VisualTeachingProject:
    """Keep one explicit region project without retaining source images or scope rights."""

    def __init__(self, *, recorder=None):
        self.recorder = recorder or VisualTeachingRecorder()
        self.region_selection = None
        self.model = None

    @property
    def examples(self):
        return self.recorder.examples

    @staticmethod
    def _anchor_matches(first, second, tolerance=0.02):
        return visual_regions_match(first, second, tolerance=tolerance)

    def select_region(self, frame_size, bounds, masks=()):
        if self.recorder.state in ("recording", "paused"):
            raise RuntimeError("Stop or pause the current visual project before changing its region")
        selection = select_unmasked_visual_region(frame_size, bounds, masks)
        if self.examples:
            anchor = self.examples[0].normalized_region
            if not self._anchor_matches(selection.normalized_region, anchor):
                raise ValueError(
                    "This project is bound to another visible region; create or select a separate project"
                )
        self.region_selection = selection
        return selection

    def clear_region_selection(self):
        self.region_selection = None
        self.recorder.stop()

    def start(self, **authorization):
        if self.region_selection is None:
            raise PermissionError("Select one visible region after authorizing the current scope")
        try:
            self.recorder.start(**authorization)
        except PermissionError:
            if authorization.get("explicit_teach_consent") is True:
                self.clear_region_selection()
            raise

    def _scope_call(self, method, *args, **values):
        source_generation = values.get("source_generation")
        valid = (
            self.recorder.state in ("recording", "paused")
            and type(source_generation) is int
            and source_generation == self.recorder.source_generation
            and values.get("scope_current") is True
            and values.get("focused") is True
        )
        try:
            result = method(*args, **values)
        except PermissionError:
            self.clear_region_selection()
            raise
        if not valid or result is False:
            self.clear_region_selection()
            return False
        return result

    @property
    def action_alignment(self):
        return self.recorder.action_alignment

    def begin_action_alignment(self, source, **scope):
        return self._scope_call(self.recorder.begin_action_alignment, source, **scope)

    def set_action(self, action, input_source, **scope):
        return self._scope_call(self.recorder.set_action, action, input_source, **scope)

    def pause(self, **scope):
        return self._scope_call(self.recorder.pause, **scope)

    def resume(self, **scope):
        return self._scope_call(self.recorder.resume, **scope)

    def stop(self):
        return self.recorder.stop()

    def _feature_for_frame(self, frame, masks):
        selection = self.region_selection
        if selection is None:
            raise PermissionError("Select a visible region before using visual teaching")
        if getattr(frame, "size", None) != selection.frame_size:
            self.clear_region_selection()
            raise PermissionError("The retained frame dimensions changed; select and authorize the scope again")
        current = select_unmasked_visual_region(frame.size, selection.bounds, masks)
        if not visual_regions_match(current.normalized_region, selection.normalized_region):
            raise PermissionError("The selected region changed; select it again before continuing")
        crop = frame.crop(selection.bounds)
        try:
            feature = extract_masked_region_feature(crop, mask_applied=True)
        finally:
            crop.close()
        return current, feature

    def capture(self, frame, *, masks=(), label_id, confirmed_label,
                frame_timestamp_ms, frame_id, source_generation, scope_current,
                focused, example_factory=None, frame_ledger=None):
        if (self.recorder.state != "recording"
                or type(source_generation) is not int
                or source_generation != self.recorder.source_generation
                or scope_current is not True or focused is not True):
            self.clear_region_selection()
            raise PermissionError("The selected scope is stale, unfocused, or no longer authorized")
        scope_mode = self.recorder.scope_mode
        try:
            if frame_ledger is not None:
                frame_ledger.validate(
                    source_generation, frame_id, scope_mode,
                )
            selection, feature = self._feature_for_frame(frame, masks)
        except PermissionError:
            self.clear_region_selection()
            raise
        row = self.recorder.capture(
            feature=feature,
            label_id=label_id,
            confirmed_label=confirmed_label,
            normalized_region=selection.normalized_region,
            frame_timestamp_ms=frame_timestamp_ms,
            frame_id=frame_id,
            source_generation=source_generation,
            scope_current=scope_current,
            focused=focused,
            example_factory=example_factory,
        )
        if frame_ledger is not None:
            frame_ledger.commit(source_generation, frame_id, scope_mode)
        self._fit_available_model()
        return row

    def capture_aligned(
        self, frame, *, action_ticket, action_scope_token, action_captured_at_ms,
        action_now_ms, mouse_action=None,
        mouse_strength_percent=_MISSING_MOUSE_STRENGTH_PERCENT, **values,
    ):
        """Record only evidence bound to the exact displayed frame and consent.

        The frame's elapsed timestamp remains separate from the monotonic
        timestamp used for alignment. A failed capture consumes the evidence.
        Mouse strength is a signed integer percentage: negative is left, zero stops, and positive is right.
        """
        if not self.action_alignment.owns(action_ticket):
            raise PermissionError("The visual action session has ended")
        strength_requested = mouse_strength_percent is not _MISSING_MOUSE_STRENGTH_PERCENT
        mouse_mark_requested = mouse_action is not None or strength_requested
        if strength_requested and mouse_action is not None:
            self.action_alignment.clear_input_evidence(action_ticket)
            raise ValueError("Specify a mouse action or strength percentage, not both")
        if strength_requested:
            if (type(mouse_strength_percent) is not int
                    or not -100 <= mouse_strength_percent <= 100):
                self.action_alignment.clear_input_evidence(action_ticket)
                raise ValueError("Mouse strength must be an integer percentage from -100 to 100")
            marked_mouse_action = float(mouse_strength_percent / 100.0)
        else:
            marked_mouse_action = mouse_action
        if (not strength_requested and mouse_mark_requested
                and (type(mouse_action) is not float or not isfinite(mouse_action)
                     or mouse_action not in (-1.0, 0.0, 1.0))):
            self.action_alignment.clear_input_evidence(action_ticket)
            raise ValueError("A manual mouse action must be exactly -1.0, 0.0, or 1.0")
        generation = values.get("source_generation")
        current = values.get("scope_current")
        focused = values.get("focused")
        if not self.recorder._scope_current(generation, current, focused):
            self.clear_region_selection()
            if mouse_mark_requested:
                self.action_alignment.clear_input_evidence(action_ticket)
            raise PermissionError("The visual teaching scope is no longer current")
        try:
            if mouse_mark_requested:
                marked = self.action_alignment.mark_frame(
                    action_ticket, marked_mouse_action,
                    frame_id=values.get("frame_id"),
                    captured_at_ms=action_captured_at_ms, now_ms=action_now_ms,
                    source_generation=generation, scope_token=action_scope_token,
                    scope_current=current, focused=focused,
                )
                if marked is not True:
                    raise PermissionError("The current displayed frame could not be marked")
            action, source = self.action_alignment.consume(
                action_ticket, frame_id=values.get("frame_id"),
                frame_elapsed_ms=values.get("frame_timestamp_ms"),
                captured_at_ms=action_captured_at_ms, now_ms=action_now_ms,
                source_generation=generation, scope_token=action_scope_token,
                scope_current=current, focused=focused,
            )
            if (mouse_mark_requested
                    and (source != "mouse" or type(action) is not float
                         or action != marked_mouse_action)):
                raise PermissionError("The manual mouse action could not be verified for this frame")
            self.recorder.set_action(
                action, source, source_generation=generation,
                scope_current=current, focused=focused,
            )
            return self.capture(frame, **values)
        finally:
            self.recorder.clear_action()
            if mouse_mark_requested:
                self.action_alignment.clear_input_evidence(action_ticket)

    def _fit_available_model(self):
        if not self.examples:
            self.model = None
            return None
        try:
            self.model = VisualTeachingModel.fit(self.examples)
        except (TypeError, ValueError):
            self.model = None
        return self.model

    def predict(self, frame, *, masks=(), scope_current, focused,
                action_source=_LEGACY_PREDICTION_SOURCE):
        if scope_current is not True or focused is not True:
            self.clear_region_selection()
            raise PermissionError("The selected scope is stale, unfocused, or no longer authorized")
        if self.model is None:
            return None
        try:
            selection, feature = self._feature_for_frame(frame, masks)
            if not self._anchor_matches(selection.normalized_region,
                                        self.model.normalized_region_anchor):
                raise PermissionError("The current visible region does not match the trained visual project")
        except PermissionError:
            self.clear_region_selection()
            raise
        self.model.reset()
        try:
            if action_source is _LEGACY_PREDICTION_SOURCE:
                return self.model.observe(0, feature)
            return self.model.observe(0, feature, action_source=action_source)
        finally:
            self.model.reset()

    def prepare_removal(self, selected_ids):
        return self.recorder.prepare_removal(selected_ids)

    def commit_removal(self, plan, *, confirmed):
        changed = self.recorder.commit_removal(plan, confirmed=confirmed)
        if changed:
            self._fit_available_model()
        return changed

    def replace_examples(self, examples):
        rows = tuple(examples)
        dataset = visual_examples_to_dict(rows)
        validated_rows = tuple(visual_examples_from_dict(dataset))
        self.clear_region_selection()
        self.recorder.replace_examples(validated_rows)
        return self._fit_available_model()


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode03
