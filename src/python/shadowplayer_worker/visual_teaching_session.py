"""Consent-bound local visual teaching session helpers. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite
import unicodedata

if __package__:
    from .visual_teaching import visual_regions_match
else:
    from visual_teaching import visual_regions_match


MAX_VISUAL_EXAMPLES = 512
MAX_REGION_DIMENSION = 1024
MAX_REGION_PIXELS = 262_144
MIN_REGION_DIMENSION = 16
REGION_ASPECT_LIMIT = 16.0
REGION_ANCHOR_TOLERANCE = 0.02
INPUT_SOURCES = frozenset({"keyboard", "mouse", "controller"})
SCOPE_MODES = frozenset({"selected_window", "one_shot_region"})


@dataclass(frozen=True, slots=True)
class VisualRegionSelection:
    """One in-bounds, unmasked crop in the current retained frame."""

    bounds: tuple[int, int, int, int]
    normalized_region: tuple[float, float, float, float]
    frame_size: tuple[int, int]


@dataclass(frozen=True, slots=True)
class VisualRemovalPlan:
    """A non-mutating, time-rebased candidate for reviewed example removal."""

    revision: int
    owner_token: object
    removed_ids: tuple[int, ...]
    remaining: tuple[object, ...]


def _strict_int(value, name: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return value


def _rect(value, name: str) -> tuple[int, int, int, int]:
    if (not isinstance(value, (tuple, list)) or len(value) != 4
            or any(type(part) is not int for part in value)):
        raise ValueError(f"{name} must contain four integer bounds")
    left, top, right, bottom = value
    if left < 0 or top < 0 or right <= left or bottom <= top:
        raise ValueError(f"{name} must have positive in-bounds dimensions")
    return left, top, right, bottom


def select_unmasked_visual_region(frame_size, bounds, masks=()) -> VisualRegionSelection:
    """Validate one visible region without modifying or reconstructing image pixels."""
    if (not isinstance(frame_size, (tuple, list)) or len(frame_size) != 2
            or any(type(part) is not int for part in frame_size)):
        raise ValueError("Frame dimensions must be positive integers")
    width, height = frame_size
    if (width < MIN_REGION_DIMENSION or height < MIN_REGION_DIMENSION
            or width > 8192 or height > 8192 or width * height > 16_000_000):
        raise ValueError("The retained frame dimensions are outside the visual teaching limits")
    left, top, right, bottom = _rect(bounds, "Selected visual region")
    if right > width or bottom > height:
        raise ValueError("The selected visual region is outside the current retained frame")
    region_width, region_height = right - left, bottom - top
    if (region_width < MIN_REGION_DIMENSION or region_height < MIN_REGION_DIMENSION
            or region_width > MAX_REGION_DIMENSION or region_height > MAX_REGION_DIMENSION
            or region_width * region_height > MAX_REGION_PIXELS):
        raise ValueError("The selected visual region is too small or exceeds its size limit")
    aspect = region_width / region_height
    if aspect < 1.0 / REGION_ASPECT_LIMIT or aspect > REGION_ASPECT_LIMIT:
        raise ValueError("The selected visual region aspect ratio is outside 1:16 through 16:1")
    if not isinstance(masks, (tuple, list)) or len(masks) > 64:
        raise ValueError("The current exclusion-mask list is invalid")
    for mask in masks:
        mask_left, mask_top, mask_right, mask_bottom = _rect(mask, "Exclusion mask")
        if mask_right > width or mask_bottom > height:
            raise ValueError("An exclusion mask is outside the current retained frame")
        if (left < mask_right and mask_left < right
                and top < mask_bottom and mask_top < bottom):
            raise PermissionError("The selected visual region intersects a black exclusion mask")
    normalized = (
        round(left / width, 6), round(top / height, 6),
        round(right / width, 6), round(bottom / height, 6),
    )
    if not (normalized[0] < normalized[2] and normalized[1] < normalized[3]):
        raise ValueError("The selected visual region is too small after normalization")
    return VisualRegionSelection(tuple(bounds), normalized, (width, height))


def validate_confirmed_label(label_id, text) -> tuple[int, str]:
    """Validate a user-confirmed short label before it enters an example row."""
    label_id = _strict_int(label_id, "Label ID", minimum=1)
    if type(text) is not str or unicodedata.normalize("NFC", text) != text:
        raise ValueError("Confirm a normalized label before recording it")
    if not 1 <= len(text) <= 32 or len(text.encode("utf-8")) > 96:
        raise ValueError("A confirmed label must contain 1–32 characters and at most 96 UTF-8 bytes")
    for character in text:
        category = unicodedata.category(character)
        if (category[0] not in ("L", "M", "N") and character != " "
                and character not in "-_.()"):
            raise ValueError("Labels may use letters, marks, numbers, spaces, and -_.() only")
    if text.strip() != text or not text.strip():
        raise ValueError("A confirmed label cannot start or end with whitespace")
    return label_id, text


def group_visual_examples(examples, *, tolerance=REGION_ANCHOR_TOLERANCE):
    """Group rows by their normalized region anchor without merging distant areas."""
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
        raise ValueError("Region tolerance must be finite")
    tolerance = float(tolerance)
    if not isfinite(tolerance) or not 0.0 <= tolerance <= REGION_ANCHOR_TOLERANCE:
        raise ValueError("Region tolerance cannot exceed 0.02")
    groups = []
    for example in tuple(examples):
        region = getattr(example, "normalized_region", None)
        if (not isinstance(region, (tuple, list)) or len(region) != 4
                or any(isinstance(part, bool) or not isinstance(part, (int, float))
                       or not isfinite(float(part)) for part in region)):
            raise ValueError("A visual example has invalid normalized region bounds")
        anchor = tuple(float(part) for part in region)
        matches = []
        for index, (existing_anchor, rows) in enumerate(groups):
            distance = max(abs(a - b) for a, b in zip(anchor, existing_anchor))
            if visual_regions_match(anchor, existing_anchor, tolerance=tolerance):
                matches.append((distance, index))
        if len(matches) > 1:
            matches.sort()
            if matches[0][0] == matches[1][0]:
                raise ValueError("The visual region matches multiple groups equally; select one explicitly")
        if matches:
            groups[matches[0][1]][1].append(example)
        else:
            groups.append((anchor, [example]))
    return tuple((anchor, tuple(rows)) for anchor, rows in groups)


def prepare_visual_example_removal(examples, selected_ids, *, revision: int,
                                   owner_token=None) -> VisualRemovalPlan:
    """Build a time-rebased removal candidate while preserving segment boundaries."""
    rows = tuple(examples)
    if len(rows) > MAX_VISUAL_EXAMPLES:
        raise ValueError("The visual example set exceeds its row limit")
    revision = _strict_int(revision, "Visual example revision")
    if not isinstance(selected_ids, (tuple, list, set, frozenset)) or not selected_ids:
        raise ValueError("Select at least one visual example to remove")
    chosen = tuple(_strict_int(value, "Example ID", minimum=1) for value in selected_ids)
    if len(set(chosen)) != len(chosen):
        raise ValueError("Selected visual example IDs must be unique")
    id_to_row = {}
    for row in rows:
        example_id = _strict_int(getattr(row, "example_id", None), "Example ID", minimum=1)
        if example_id in id_to_row:
            raise ValueError("Visual example IDs must be unique")
        id_to_row[example_id] = row
    if not set(chosen).issubset(id_to_row):
        raise ValueError("A selected visual example is no longer available")
    chosen_set = set(chosen)
    remaining = [row for row in rows if row.example_id not in chosen_set]

    segments = {}
    order = []
    for row in remaining:
        segment_id = _strict_int(getattr(row, "segment_id", None), "Segment ID")
        if segment_id not in segments:
            segments[segment_id] = []
            order.append(segment_id)
        segments[segment_id].append(row)
    if order != sorted(order):
        raise ValueError("Visual segments must remain in chronological order")

    rebased = []
    for new_segment_id, old_segment_id in enumerate(order, start=1):
        segment_rows = segments[old_segment_id]
        times = [
            _strict_int(getattr(row, "relative_time_ms", None), "Relative time")
            for row in segment_rows
        ]
        if any(current <= prior for prior, current in zip(times, times[1:])):
            raise ValueError("Relative times must increase strictly within each segment")
        base = times[0]
        for row, timestamp in zip(segment_rows, times):
            rebased.append(replace(
                row, relative_time_ms=timestamp - base, segment_id=new_segment_id,
            ))
    if len(group_visual_examples(rebased)) > 1:
        raise ValueError(
            "Removal would split one visual project across incompatible region anchors; "
            "choose a different row set or export the existing project first"
        )
    return VisualRemovalPlan(revision, owner_token, tuple(sorted(chosen)), tuple(rebased))


# Preview delivery is up to four frames per second and controller polling is 50 ms.
# A frame may be 500 ms old at review, but action evidence is limited to 150 ms.
MAX_ALIGNED_FRAME_AGE_MS = 500
MAX_ACTION_SAMPLE_GAP_MS = 150

_KEY_ACTIONS = {
    "Left": -1.0, "a": -1.0, "Right": 1.0, "d": 1.0,
    "space": 0.0, "Down": 0.0,
}


class VisualActionAlignment:
    """Bind transient input evidence to one authorized displayed frame.

    All times are integer milliseconds from the same monotonic clock. The caller
    supplies a fresh scope identity for each consent and invalidates it on changes.
    No input history, image or absolute time is included in a recorded example.
    """

    def __init__(self):
        self.clear()

    def clear(self):
        self._ticket = None
        self._scope = None
        self._generation = None
        self._source = None
        self._mode = None
        self._now = None
        self._frame_id = None
        self._captured = None
        self._elapsed = None
        self._clock_origin = None
        self._frame_action = None
        self._frame_consumed = False
        self._keys = set()
        self._key_time = None
        self._controller = None

    def begin(self, *, source, scope_mode, source_generation, scope_token,
              now_ms, scope_current, focused):
        if (type(source) is not str or source not in (*INPUT_SOURCES, "no_action")
                or type(scope_mode) is not str or scope_mode not in SCOPE_MODES
                or type(source_generation) is not int or source_generation < 1
                or scope_token is None or type(now_ms) is not int or now_ms < 0
                or scope_current is not True or focused is not True):
            raise PermissionError("Current visual teaching consent and a monotonic time are required")
        self.clear()
        self._ticket = object()
        self._scope = scope_token
        self._generation = source_generation
        self._source = source
        self._mode = scope_mode
        self._now = now_ms
        return self._ticket

    def owns(self, ticket):
        """Return whether this callback belongs to the active consent session."""
        return ticket is not None and ticket is self._ticket

    def clear_input_evidence(self, ticket):
        """Discard input on focus loss without allowing an old callback to clear a new session."""
        if not self.owns(ticket):
            return False
        self._keys.clear()
        self._key_time = None
        self._controller = None
        self._frame_action = None
        return True

    def _check(self, ticket, *, source_generation, scope_token, now_ms,
               scope_current, focused):
        # An old callback must never invalidate a newer session.
        if ticket is None or ticket is not self._ticket:
            raise PermissionError("The visual action session has ended")
        if (type(source_generation) is not int or source_generation != self._generation
                or scope_token is not self._scope or scope_current is not True
                or focused is not True or type(now_ms) is not int or now_ms < self._now):
            self.clear()
            raise PermissionError("Visual action scope or monotonic time changed")
        self._now = now_ms

    def _frame_is_current(self, frame_id, captured_at_ms, now_ms):
        if (type(frame_id) is not int or type(captured_at_ms) is not int
                or self._frame_id != frame_id or self._captured != captured_at_ms
                or self._frame_consumed or captured_at_ms > now_ms):
            return False
        return (self._mode == "one_shot_region"
                or now_ms - captured_at_ms <= MAX_ALIGNED_FRAME_AGE_MS)

    def bind_frame(self, ticket, *, frame_id, captured_at_ms, frame_elapsed_ms, **scope):
        self._check(ticket, **scope)
        now = scope["now_ms"]
        if (type(frame_id) is not int or frame_id < 1
                or type(captured_at_ms) is not int or captured_at_ms < 0
                or type(frame_elapsed_ms) is not int or frame_elapsed_ms < 0
                or captured_at_ms < frame_elapsed_ms or captured_at_ms > now
                or (self._clock_origin is not None and
                    captured_at_ms - frame_elapsed_ms != self._clock_origin)
                or (self._elapsed is not None and frame_elapsed_ms <= self._elapsed)
                or (self._mode != "one_shot_region" and now - captured_at_ms > MAX_ALIGNED_FRAME_AGE_MS)
                or (self._frame_id is not None and
                    (frame_id <= self._frame_id or captured_at_ms <= self._captured))
                or (self._mode == "one_shot_region" and self._frame_id is not None)):
            self._frame_action = None
            self._frame_consumed = True
            raise ValueError("The displayed frame is stale or out of order")
        self._frame_id, self._captured = frame_id, captured_at_ms
        self._elapsed = frame_elapsed_ms
        self._clock_origin = captured_at_ms - frame_elapsed_ms
        self._frame_consumed = False
        self._frame_action = None
        if self._mode == "one_shot_region":
            return
        if (self._source == "keyboard" and self._keys and self._key_time is not None
                and self._key_time <= captured_at_ms):
            values = {_KEY_ACTIONS[key] for key in self._keys}
            if len(values) == 1:
                self._frame_action = (next(iter(values)), "keyboard")
        elif self._source == "controller" and self._controller is not None:
            at_ms, value = self._controller
            if 0 <= captured_at_ms - at_ms <= MAX_ACTION_SAMPLE_GAP_MS:
                self._frame_action = (value, "controller")

    def keyboard_event(self, ticket, key, pressed, **scope):
        self._check(ticket, **scope)
        if self._source != "keyboard" or self._mode == "one_shot_region":
            return False
        if type(key) is not str or key not in _KEY_ACTIONS or type(pressed) is not bool:
            return False
        if (key in self._keys) == pressed:
            return False
        if pressed:
            self._keys.add(key)
        else:
            self._keys.discard(key)
        self._key_time = scope["now_ms"]
        # A later event cannot annotate an already displayed frame.
        self._frame_action = None
        return True

    def controller_sample(self, ticket, value, **scope):
        self._check(ticket, **scope)
        if self._source != "controller" or self._mode == "one_shot_region":
            return False
        if value is None:
            self._controller = None
            self._frame_action = None
            return False
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not -1.0 <= value <= 1.0 or not isfinite(value)):
            self._controller = None
            self._frame_action = None
            raise ValueError("Controller action must be finite and within minus one through one")
        value = float(value)
        if self._frame_action is not None and self._frame_action != (value, "controller"):
            self._frame_action = None
        self._controller = (scope["now_ms"], value)
        return True

    def mark_frame(self, ticket, action, *, frame_id, captured_at_ms, **scope):
        self._check(ticket, **scope)
        if (self._source == "no_action" or
                (self._source != "mouse" and self._mode != "one_shot_region")):
            raise PermissionError("Only an explicit mark for the displayed frame is allowed")
        if not self._frame_is_current(frame_id, captured_at_ms, scope["now_ms"]):
            self._frame_action = None
            return False
        if (isinstance(action, bool) or not isinstance(action, (int, float))
                or not -1.0 <= action <= 1.0 or not isfinite(action)):
            self._frame_action = None
            raise ValueError("The marked action must be finite and within minus one through one")
        self._frame_action = (float(action), self._source)
        return True

    def consume(self, ticket, *, frame_id, captured_at_ms, frame_elapsed_ms, **scope):
        self._check(ticket, **scope)
        now = scope["now_ms"]
        if (type(frame_elapsed_ms) is not int or frame_elapsed_ms != self._elapsed
                or not self._frame_is_current(frame_id, captured_at_ms, now)):
            self._frame_action = None
            raise PermissionError("The displayed frame is stale or was already used")
        action = self._frame_action
        if (action is not None and action[1] == "controller" and self._mode != "one_shot_region"
                and (self._controller is None
                     or now - self._controller[0] > MAX_ACTION_SAMPLE_GAP_MS)):
            action = None
        if (action is not None and action[1] == "keyboard" and self._mode != "one_shot_region"
                and not self._keys):
            action = None
        self._frame_action = None
        self._frame_consumed = True
        return action if action is not None else (None, "no_action")

class VisualTeachingRecorder:
    """Record explicitly confirmed examples from one authorized scope generation."""

    def __init__(self, *, max_examples=MAX_VISUAL_EXAMPLES):
        self._max_examples = _strict_int(max_examples, "Maximum examples", minimum=1)
        if self._max_examples > MAX_VISUAL_EXAMPLES:
            raise ValueError("Maximum examples cannot exceed 512")
        self._examples: tuple[object, ...] = ()
        self._next_example_id = 1
        self._revision = 0
        self._state = "stopped"
        self._scope_mode = None
        self._source_generation = None
        self._selected_inputs = frozenset()
        self._segment_id = 0
        self._segment_origin_ms = None
        self._last_timestamp_ms = None
        self._action = None
        self._input_source = "no_action"
        self._one_shot_used = False
        self._highest_source_generation = 0
        self._highest_one_shot_generation = 0
        self._last_frame_generation = 0
        self._last_consumed_frame_id = 0
        self._region_anchor = None
        self._owner_token = object()
        self.action_alignment = VisualActionAlignment()

    @property
    def examples(self):
        return self._examples

    @property
    def revision(self):
        return self._revision

    @property
    def state(self):
        return self._state

    @property
    def scope_mode(self):
        return self._scope_mode

    @property
    def source_generation(self):
        return self._source_generation

    @property
    def pending_action(self):
        return self._action, self._input_source

    def start(self, *, scope_mode, source_generation, selected_inputs=(),
              scope_authorized, explicit_teach_consent, focused):
        if type(scope_mode) is not str or scope_mode not in SCOPE_MODES:
            raise ValueError("Choose a selected window or one-shot region scope")
        source_generation = _strict_int(source_generation, "Source generation", minimum=1)
        if (scope_authorized is not True or explicit_teach_consent is not True
                or focused is not True):
            raise PermissionError("A current authorized scope, explicit teaching consent, and focus are required")
        if self._state in ("recording", "paused"):
            raise RuntimeError("Stop the current visual teaching session before starting another")
        if source_generation < self._highest_source_generation:
            raise PermissionError("A stale source generation cannot start visual teaching")
        if (scope_mode == "one_shot_region"
                and source_generation <= self._highest_one_shot_generation):
            raise PermissionError("A one-shot source generation can provide only one visual example")
        if not isinstance(selected_inputs, (tuple, list, set, frozenset)):
            raise ValueError("Selected input sources are invalid")
        selected = frozenset(selected_inputs)
        if any(type(source) is not str or source not in INPUT_SOURCES for source in selected):
            raise ValueError("Selected input source is unsupported")
        if source_generation > self._highest_source_generation:
            self._highest_source_generation = source_generation
            self._last_frame_generation = source_generation
            self._last_consumed_frame_id = 0
        self._segment_id = max(
            (row.segment_id for row in self._examples), default=0,
        ) + 1
        self.action_alignment.clear()
        self._scope_mode = scope_mode
        self._source_generation = source_generation
        self._selected_inputs = selected
        self._segment_origin_ms = None
        self._last_timestamp_ms = None
        self._action = None
        self._input_source = "no_action"
        self._one_shot_used = False
        self._state = "recording"

    def _scope_current(self, source_generation, scope_current, focused):
        valid = (
            self._state == "recording"
            and type(source_generation) is int
            and source_generation == self._source_generation
            and scope_current is True
            and focused is True
        )
        if not valid and self._state in ("recording", "paused"):
            self.stop()
        return valid

    def set_action(self, action, input_source, *, source_generation,
                   scope_current, focused):
        if not self._scope_current(source_generation, scope_current, focused):
            return False
        if action is None:
            if input_source != "no_action":
                raise ValueError("An unannotated action must use no_action")
            self.clear_action()
            return True
        if (isinstance(action, bool) or not isinstance(action, (int, float))
                or not isfinite(float(action)) or not -1.0 <= float(action) <= 1.0):
            raise ValueError("A demonstrated action must be finite and within -1 through 1")
        if (type(input_source) is not str or input_source not in INPUT_SOURCES
                or input_source == "no_action" or input_source not in self._selected_inputs):
            raise PermissionError("The action source must be explicitly selected for this session")
        self._action = float(action)
        self._input_source = input_source
        return True

    def begin_action_alignment(self, source, *, scope_token, source_generation,
                               now_ms, scope_current, focused):
        """Start a fresh, explicitly selected source for this recording session."""
        if not self._scope_current(source_generation, scope_current, focused):
            raise PermissionError("The visual teaching scope is no longer current")
        if type(source) is not str or (source != "no_action" and source not in self._selected_inputs):
            raise PermissionError("Select the action source for this teaching session")
        self.clear_action()
        return self.action_alignment.begin(
            source=source, scope_mode=self._scope_mode, source_generation=source_generation,
            scope_token=scope_token, now_ms=now_ms, scope_current=scope_current, focused=focused,
        )

    def clear_action(self):
        self._action = None
        self._input_source = "no_action"

    def pause(self, *, source_generation, scope_current, focused):
        if not self._scope_current(source_generation, scope_current, focused):
            return False
        self.clear_action()
        self.action_alignment.clear()
        self._state = "paused"
        self._segment_origin_ms = None
        self._last_timestamp_ms = None
        return True

    def resume(self, *, source_generation, scope_current, focused):
        if (self._state != "paused" or type(source_generation) is not int
                or source_generation != self._source_generation
                or scope_current is not True or focused is not True):
            self.stop()
            return False
        self._segment_id += 1
        self._segment_origin_ms = None
        self._last_timestamp_ms = None
        self.clear_action()
        self.action_alignment.clear()
        self._state = "recording"
        return True

    def stop(self):
        self.clear_action()
        self.action_alignment.clear()
        self._state = "stopped"
        self._scope_mode = None
        self._source_generation = None
        self._selected_inputs = frozenset()
        self._segment_origin_ms = None
        self._last_timestamp_ms = None
        return self._examples

    def capture(self, *, feature, label_id, confirmed_label, normalized_region,
                frame_timestamp_ms, frame_id, source_generation, scope_current,
                focused, example_factory=None):
        if not self._scope_current(source_generation, scope_current, focused):
            raise PermissionError("The selected scope is stale, unfocused, or no longer authorized")
        if feature is None:
            raise ValueError("A bounded visual feature is required")
        if len(self._examples) >= self._max_examples:
            raise ValueError("Visual teaching reached 512 examples; export or review rows before recording more")
        label_id, confirmed_label = validate_confirmed_label(label_id, confirmed_label)
        if (not isinstance(normalized_region, (tuple, list)) or len(normalized_region) != 4
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not isfinite(float(value)) for value in normalized_region)):
            raise ValueError("A normalized visual region is required")
        region = tuple(float(value) for value in normalized_region)
        if not (0.0 <= region[0] < region[2] <= 1.0
                and 0.0 <= region[1] < region[3] <= 1.0):
            raise ValueError("The normalized visual region is outside the selected scope")
        if (self._region_anchor is not None
                and not visual_regions_match(
                    region, self._region_anchor, tolerance=REGION_ANCHOR_TOLERANCE,
                )):
            raise ValueError("This visual project is bound to a different region; start or select another project")
        for row in self._examples:
            if ((row.label_id == label_id and row.confirmed_label != confirmed_label)
                    or (row.confirmed_label == confirmed_label and row.label_id != label_id)):
                raise ValueError("Each confirmed label and label ID must map one-to-one")
        timestamp = _strict_int(frame_timestamp_ms, "Frame timestamp")
        frame_id = _strict_int(frame_id, "Frame token", minimum=1)
        if (self._source_generation == self._last_frame_generation
                and frame_id <= self._last_consumed_frame_id):
            raise ValueError("This displayed frame was already used; capture a new authorized frame")
        if self._last_timestamp_ms is not None and timestamp <= self._last_timestamp_ms:
            raise ValueError("Visual example timestamps must increase within a teaching segment")
        if self._scope_mode == "one_shot_region" and self._one_shot_used:
            raise ValueError("One selected display image can provide only one visual example")
        if self._segment_origin_ms is None:
            segment_origin_ms = timestamp
            relative_time_ms = 0
        else:
            segment_origin_ms = self._segment_origin_ms
            relative_time_ms = timestamp - self._segment_origin_ms
            if relative_time_ms <= 0:
                raise ValueError("Visual example timestamps must increase within a teaching segment")
        factory = example_factory or _default_visual_example_factory
        example = factory(
            example_id=self._next_example_id,
            feature=feature,
            label_id=label_id,
            confirmed_label=confirmed_label,
            relative_time_ms=relative_time_ms,
            segment_id=self._segment_id,
            action=self._action,
            normalized_region=region,
            input_source=self._input_source,
        )
        expected = {
            "example_id": self._next_example_id,
            "feature": feature,
            "label_id": label_id,
            "confirmed_label": confirmed_label,
            "relative_time_ms": relative_time_ms,
            "segment_id": self._segment_id,
            "action": self._action,
            "normalized_region": region,
            "input_source": self._input_source,
        }
        if any(getattr(example, name, object()) != value for name, value in expected.items()):
            raise ValueError("The visual example factory returned inconsistent data")
        self._examples = self._examples + (example,)
        self._segment_origin_ms = segment_origin_ms
        if self._region_anchor is None:
            self._region_anchor = region
        self._next_example_id += 1
        self._revision += 1
        self._last_timestamp_ms = timestamp
        self._last_frame_generation = self._source_generation
        self._last_consumed_frame_id = frame_id
        if self._scope_mode == "one_shot_region":
            self._one_shot_used = True
            self._highest_one_shot_generation = self._source_generation
            self.stop()
        else:
            self.clear_action()
        return example

    def prepare_removal(self, selected_ids):
        return prepare_visual_example_removal(
            self._examples, selected_ids, revision=self._revision,
            owner_token=self._owner_token,
        )

    def commit_removal(self, plan: VisualRemovalPlan, *, confirmed):
        if (type(plan) is not VisualRemovalPlan or plan.owner_token is not self._owner_token
                or plan.revision != self._revision):
            raise ValueError("The visual example list changed; review the removal again")
        if confirmed is not True:
            return False
        current = prepare_visual_example_removal(
            self._examples, plan.removed_ids, revision=self._revision,
            owner_token=self._owner_token,
        )
        if current.remaining != plan.remaining or current.removed_ids != plan.removed_ids:
            raise ValueError("The visual removal candidate no longer matches the current project")
        self.stop()
        self._examples = current.remaining
        self._region_anchor = (
            tuple(self._examples[0].normalized_region) if self._examples else None
        )
        self._revision += 1
        return True

    def replace_examples(self, examples):
        """Load validated numeric rows without restoring capture or input permission."""
        rows = tuple(examples)
        if len(rows) > self._max_examples:
            raise ValueError("The loaded visual example set exceeds its row limit")
        ids = [
            _strict_int(getattr(row, "example_id", None), "Example ID", minimum=1)
            for row in rows
        ]
        if len(set(ids)) != len(ids):
            raise ValueError("Loaded visual example IDs must be unique")
        groups = group_visual_examples(rows)
        if len(groups) > 1:
            raise ValueError("A visual project can contain one region group; load a region group explicitly")
        labels = {}
        for row in rows:
            if ((row.label_id in labels and labels[row.label_id] != row.confirmed_label)
                    or (row.confirmed_label in labels.values()
                        and labels.get(row.label_id) != row.confirmed_label)):
                raise ValueError("Each confirmed label and label ID must map one-to-one")
            labels[row.label_id] = row.confirmed_label
        self.stop()
        self._examples = rows
        self._region_anchor = tuple(rows[0].normalized_region) if rows else None
        self._next_example_id = max(ids, default=0) + 1
        self._revision += 1
        return self._examples


def _default_visual_example_factory(**values):
    if __package__:
        from .visual_teaching import VisualExample
    else:
        from visual_teaching import VisualExample
    return VisualExample(**values)


# Signature: OpenAI-Codex
