"""Local visual review helpers for an explicitly authorized masked frame. OpenAI-Codex_beta_ml_eval."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
import hashlib
import hmac
import json
import math
import secrets
from typing import Literal

from shadowplayer_worker.teaching import visual_teaching as _visual


Rect = tuple[int, int, int, int]
ReviewStatus = Literal["supported", "unknown", "conflict", "manual_review", "blocked"]
ModelStatus = Literal["supported", "unknown", "conflict"]

MAX_FRAME_DIMENSION = 8192
MAX_FRAME_PIXELS = 16_000_000
MAX_MASKS = 64
MAX_SELECTIONS = 8
MAX_MODEL_REVISION_BYTES = 4 * 1024 * 1024
MAX_CAPTURED_AT_MS = 2**63 - 1


def _integer(value, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} through {high}")
    return value


def _frame_size(value) -> tuple[int, int]:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError("frame_size must contain width and height")
    width = _integer(value[0], "frame width", 1, MAX_FRAME_DIMENSION)
    height = _integer(value[1], "frame height", 1, MAX_FRAME_DIMENSION)
    if width * height > MAX_FRAME_PIXELS:
        raise ValueError("frame_size exceeds the safe pixel limit")
    return width, height


def _normalized_region(value) -> tuple[float, float, float, float]:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError("normalized_region must contain left, top, right, bottom")
    result = []
    for coordinate in value:
        if type(coordinate) not in (int, float):
            raise ValueError("normalized_region coordinates must be finite numbers")
        try:
            number = float(coordinate)
        except OverflowError as error:
            raise ValueError("normalized_region coordinates must be finite numbers") from error
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ValueError("normalized_region coordinates must be from 0 through 1")
        result.append(number)
    left, top, right, bottom = result
    if left >= right or top >= bottom:
        raise ValueError("normalized_region must have positive width and height")
    return left, top, right, bottom


def _rect(value, name: str, frame_size: tuple[int, int] | None = None) -> Rect:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError(f"{name} must contain left, top, right, bottom")
    if any(type(coordinate) is not int for coordinate in value):
        raise ValueError(f"{name} coordinates must be integers")
    left, top, right, bottom = value
    if left < 0 or top < 0 or left >= right or top >= bottom:
        raise ValueError(f"{name} must have positive in-frame area")
    if frame_size is not None and (right > frame_size[0] or bottom > frame_size[1]):
        raise ValueError(f"{name} lies outside the frame")
    return left, top, right, bottom


def project_region(frame_size, normalized_region) -> Rect:
    """Project a normalized region with independent Python round() calls per edge."""
    width, height = _frame_size(frame_size)
    left, top, right, bottom = _normalized_region(normalized_region)
    projected = (
        round(left * width), round(top * height),
        round(right * width), round(bottom * height),
    )
    pixel_region = _rect(projected, "projected region", (width, height))
    region_width = pixel_region[2] - pixel_region[0]
    region_height = pixel_region[3] - pixel_region[1]
    aspect_ratio = region_width / region_height
    if (region_width < _visual.MIN_REGION_DIMENSION
            or region_height < _visual.MIN_REGION_DIMENSION
            or region_width > _visual.MAX_REGION_DIMENSION
            or region_height > _visual.MAX_REGION_DIMENSION
            or region_width * region_height > _visual.MAX_REGION_PIXELS
            or aspect_ratio > _visual.MAX_ASPECT_RATIO
            or aspect_ratio < 1 / _visual.MAX_ASPECT_RATIO):
        raise ValueError("projected region dimensions are outside the visual feature limits")
    return pixel_region


@dataclass(frozen=True, slots=True)
class ScreenReviewSelection:
    """One numbered visual project and its exact frame-space region."""

    slot: int
    pixel_region: Rect
    normalized_region: tuple[float, float, float, float]
    model: _visual.VisualTeachingModel

    def __post_init__(self):
        _integer(self.slot, "slot", 1, 2_147_483_647)
        object.__setattr__(self, "pixel_region", _rect(self.pixel_region, "pixel_region"))
        object.__setattr__(self, "normalized_region", _normalized_region(self.normalized_region))
        if not isinstance(self.model, _visual.VisualTeachingModel):
            raise ValueError("model must be a validated VisualTeachingModel")


@dataclass(frozen=True, slots=True)
class FrameReviewItem:
    slot: int
    pixel_region: Rect
    normalized_region: tuple[float, float, float, float]
    model_revision: str
    model_status: ModelStatus | None
    review_status: ReviewStatus
    label_id: int | None
    confirmed_label: str | None
    support_count: int
    distance: float | None
    changed: bool | None
    review_reason: str | None = None

    def __post_init__(self):
        _integer(self.slot, "slot", 1, 2_147_483_647)
        object.__setattr__(self, "pixel_region", _rect(self.pixel_region, "pixel_region"))
        object.__setattr__(self, "normalized_region", _normalized_region(self.normalized_region))
        if (not isinstance(self.model_revision, str) or len(self.model_revision) != 64
                or any(character not in "0123456789abcdef" for character in self.model_revision)):
            raise ValueError("model_revision must be a lowercase SHA-256 digest")
        if self.model_status not in (None, "supported", "unknown", "conflict"):
            raise ValueError("model_status is invalid")
        if self.review_status not in ("supported", "unknown", "conflict", "manual_review", "blocked"):
            raise ValueError("review_status is invalid")
        if self.review_status == "supported":
            if self.model_status != "supported":
                raise ValueError("supported review results require model_status=supported")
            _integer(self.label_id, "label_id", 1, 2_147_483_647)
            if not isinstance(self.confirmed_label, str) or not self.confirmed_label:
                raise ValueError("supported results require a confirmed label")
        elif self.label_id is not None or self.confirmed_label is not None:
            raise ValueError("non-supported results must not expose labels")
        _integer(self.support_count, "support_count", 0, _visual.MAX_EXAMPLES)
        if (self.review_status == "supported"
                and self.support_count < _visual.MIN_PREDICTION_SUPPORT):
            raise ValueError("supported results require at least two strict examples")
        if self.distance is not None:
            if type(self.distance) not in (int, float):
                raise ValueError("distance must be finite or None")
            try:
                distance = float(self.distance)
            except OverflowError as error:
                raise ValueError("distance must be finite or None") from error
            if not math.isfinite(distance) or not 0.0 <= distance <= 1.0:
                raise ValueError("distance must be finite and from 0 through 1")
            object.__setattr__(self, "distance", distance)
        if (self.review_status == "supported"
                and (self.distance is None or self.distance > _visual.SUPPORT_RADIUS)):
            raise ValueError("supported results require a distance within SUPPORT_RADIUS")
        if self.changed is not None and type(self.changed) is not bool:
            raise ValueError("changed must be a boolean or None")
        if self.review_status != "supported" and self.changed is not None:
            raise ValueError("non-supported results must leave changed as None")
        if self.review_reason not in (None, "small_color_detail"):
            raise ValueError("review_reason is invalid")
        if self.review_reason is not None and self.review_status != "manual_review":
            raise ValueError("review_reason requires manual_review")


@dataclass(frozen=True, slots=True)
class FrameReviewSnapshot:
    source_generation: int
    frame_id: int
    captured_at_ms: int
    frame_size: tuple[int, int]
    masks: tuple[Rect, ...]
    items: tuple[FrameReviewItem, ...]
    total_pixels: int
    masked_pixels: int
    visible_pixels: int
    reviewed_pixels: int
    supported_pixels: int
    unreviewed_pixels: int

    def __post_init__(self):
        _integer(self.source_generation, "source_generation", 0, 2_147_483_647)
        _integer(self.frame_id, "frame_id", 1, 2_147_483_647)
        _integer(self.captured_at_ms, "captured_at_ms", 0, MAX_CAPTURED_AT_MS)
        object.__setattr__(self, "frame_size", _frame_size(self.frame_size))
        if not isinstance(self.masks, tuple) or not isinstance(self.items, tuple):
            raise ValueError("masks and items must be immutable tuples")
        if len(self.masks) > MAX_MASKS or not 1 <= len(self.items) <= MAX_SELECTIONS:
            raise ValueError("snapshot mask or item count is outside the safe limit")
        normalized_masks = tuple(_rect(mask, "mask", self.frame_size) for mask in self.masks)
        if normalized_masks != tuple(sorted(normalized_masks)):
            raise ValueError("masks must be sorted")
        object.__setattr__(self, "masks", normalized_masks)
        if any(not isinstance(item, FrameReviewItem) for item in self.items):
            raise ValueError("items must contain FrameReviewItem values")
        if tuple(item.slot for item in self.items) != tuple(sorted(item.slot for item in self.items)):
            raise ValueError("items must be sorted by slot")
        if len({item.slot for item in self.items}) != len(self.items):
            raise ValueError("item slots must be unique")
        for item in self.items:
            if project_region(self.frame_size, item.normalized_region) != item.pixel_region:
                raise ValueError("item pixel_region does not match its normalized projection")
            intersects_mask = any(_intersects(item.pixel_region, mask) for mask in normalized_masks)
            if intersects_mask != (item.review_status == "blocked"):
                raise ValueError("blocked review status must match mask intersection")
        total = self.frame_size[0] * self.frame_size[1]
        for name in ("total_pixels", "masked_pixels", "visible_pixels", "reviewed_pixels",
                     "supported_pixels", "unreviewed_pixels"):
            _integer(getattr(self, name), name, 0, total)
        if (self.total_pixels != total
                or self.masked_pixels + self.visible_pixels != total
                or self.reviewed_pixels + self.unreviewed_pixels != self.visible_pixels
                or self.supported_pixels > self.reviewed_pixels):
            raise ValueError("pixel counts are inconsistent")
        expected_masked = _union_area(normalized_masks)
        expected_reviewed = _union_area(
            item.pixel_region for item in self.items if item.review_status != "blocked"
        )
        expected_supported = _union_area(
            item.pixel_region for item in self.items if item.review_status == "supported"
        )
        if (self.masked_pixels != expected_masked
                or self.visible_pixels != total - expected_masked
                or self.reviewed_pixels != expected_reviewed
                or self.supported_pixels != expected_supported
                or self.unreviewed_pixels != self.visible_pixels - expected_reviewed):
            raise ValueError("pixel counts do not match the exact geometric unions")


def _validate_masks(masks, frame_size: tuple[int, int]) -> tuple[Rect, ...]:
    if not isinstance(masks, (tuple, list)) or len(masks) > MAX_MASKS:
        raise ValueError(f"masks must contain no more than {MAX_MASKS} rectangles")
    return tuple(sorted(_rect(mask, "mask", frame_size) for mask in masks))


def _union_area(rectangles) -> int:
    rects = tuple(rectangles)
    if not rects:
        return 0
    x_edges = sorted({edge for rect in rects for edge in (rect[0], rect[2])})
    area = 0
    for left, right in zip(x_edges, x_edges[1:]):
        if left == right:
            continue
        intervals = sorted(
            (top, bottom) for x0, top, x1, bottom in rects
            if x0 < right and x1 > left
        )
        covered = 0
        current_start = current_end = None
        for start, end in intervals:
            if current_start is None:
                current_start, current_end = start, end
            elif start <= current_end:
                current_end = max(current_end, end)
            else:
                covered += current_end - current_start
                current_start, current_end = start, end
        if current_start is not None:
            covered += current_end - current_start
        area += (right - left) * covered
    return area


def _intersects(first: Rect, second: Rect) -> bool:
    return (max(first[0], second[0]) < min(first[2], second[2])
            and max(first[1], second[1]) < min(first[3], second[3]))


def _model_revision(examples) -> str:
    document = [example.to_dict() for example in examples]
    encoded = json.dumps(
        document, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > MAX_MODEL_REVISION_BYTES:
        raise ValueError("The visual model revision exceeds the safe size limit")
    return hashlib.sha256(encoded).hexdigest()


def _luma_comparison(first, second) -> tuple[float, float, float, float]:
    if len(first.luma_grid) != _visual.LUMA_VALUE_COUNT or len(second.luma_grid) != _visual.LUMA_VALUE_COUNT:
        raise ValueError("visual luma grids have an unsupported shape")
    first_mean = sum(first.luma_grid) / _visual.LUMA_VALUE_COUNT
    second_mean = sum(second.luma_grid) / _visual.LUMA_VALUE_COUNT
    x = [value - first_mean for value in first.luma_grid]
    y = [value - second_mean for value in second.luma_grid]
    errors = [left - right for left, right in zip(x, y, strict=True)]
    denominator = 2 * (sum(value * value for value in x)
                       + sum(value * value for value in y))
    residual = sum(error * error for error in errors)
    peak_scale = max(
        1.0,
        float(max(first.luma_grid) - min(first.luma_grid)),
        float(max(second.luma_grid) - min(second.luma_grid)),
    )
    peak = max((abs(error) for error in errors), default=0.0) / peak_scale
    return residual, denominator, peak, sum(value * value for value in sorted(errors, key=lambda value: abs(value), reverse=True)[:8])


def _near_identical(first, second) -> bool:
    residual, denominator, peak, _ = _luma_comparison(first, second)
    if residual == 0.0:
        return True
    return (denominator > 0.0
            and residual <= (0.015 ** 2) * denominator
            and peak <= 0.045)


def _original_luma_passes(first, second) -> bool:
    residual, denominator, peak, largest_eight = _luma_comparison(first, second)
    if residual == 0.0:
        return True
    if denominator <= 0.0:
        return False
    if residual <= (0.015 ** 2) * denominator and peak <= 0.045:
        return True
    return (residual <= (0.07 ** 2) * denominator
            and peak <= 0.10
            and largest_eight <= 0.75 * residual)


def _chroma_consistent(first, second) -> bool:
    """Require stable saturated color evidence while ignoring near-gray cells."""
    if (len(first.chroma_grid) != _visual.CHROMA_VALUE_COUNT
            or len(second.chroma_grid) != _visual.CHROMA_VALUE_COUNT):
        return False
    for index in range(0, _visual.CHROMA_VALUE_COUNT, 2):
        first_red, first_green = first.chroma_grid[index:index + 2]
        second_red, second_green = second.chroma_grid[index:index + 2]
        first_vector = (first_red - 85, first_green - 85,
                        170 - first_red - first_green)
        second_vector = (second_red - 85, second_green - 85,
                         170 - second_red - second_green)
        first_range = max(first_vector) - min(first_vector)
        second_range = max(second_vector) - min(second_vector)
        low, high = sorted((first_range, second_range))
        if high < 20:
            continue
        if 3 * low < high:
            return False
        dot = sum(left * right for left, right in zip(first_vector, second_vector, strict=True))
        first_norm = sum(value * value for value in first_vector)
        second_norm = sum(value * value for value in second_vector)
        if (dot <= 0
                or 100 * dot * dot < 96 * first_norm * second_norm):
            return False
    return True


def _has_underresolved_color_detail(image) -> bool:
    """Detect vivid-color areas smaller than one cell in the chroma descriptor."""
    from PIL import Image, ImageChops

    if not isinstance(image, Image.Image):
        raise ValueError("A cropped Pillow image is required")
    with ExitStack() as stack:
        rgba = image.convert("RGBA")
        stack.callback(rgba.close)
        black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        stack.callback(black.close)
        visible = Image.alpha_composite(black, rgba)
        stack.callback(visible.close)
        red, green, blue, alpha = visible.split()
        for channel in (red, green, blue, alpha):
            stack.callback(channel.close)

        brightest_rg = ImageChops.lighter(red, green)
        stack.callback(brightest_rg.close)
        brightest = ImageChops.lighter(brightest_rg, blue)
        stack.callback(brightest.close)
        darkest_rg = ImageChops.darker(red, green)
        stack.callback(darkest_rg.close)
        darkest = ImageChops.darker(darkest_rg, blue)
        stack.callback(darkest.close)
        color_range = ImageChops.subtract(brightest, darkest)
        stack.callback(color_range.close)

        vivid_pixels = sum(color_range.histogram()[64:])
        area = image.size[0] * image.size[1]
        color_cells = _visual.FEATURE_CHROMA_WIDTH * _visual.FEATURE_CHROMA_HEIGHT
        return 0 < vivid_pixels * color_cells < area


def _supporting_examples(model, feature, label_id):
    rows = []
    for example in model.examples:
        if example.label_id != label_id:
            continue
        distance = _visual._feature_distance(feature, example.feature)
        if (distance <= _visual.SUPPORT_RADIUS
                and _visual._shape_consistent(feature, example.feature)
                and _chroma_consistent(feature, example.feature)):
            rows.append((distance, example))
    rows.sort(key=lambda row: (row[0], row[1].example_id))
    return rows


def _translated_crop(image, dx: int, dy: int):
    from PIL import Image

    width, height = image.size
    shifted = Image.new(image.mode, image.size)
    try:
        source = image.load()
        pixels = shifted.load()
        for y in range(height):
            source_y = max(0, min(height - 1, y - dy))
            for x in range(width):
                source_x = max(0, min(width - 1, x - dx))
                pixels[x, y] = source[source_x, source_y]
        return shifted
    except Exception:
        shifted.close()
        raise


def _luma_supported_rows(feature, supporting, *, shifted: bool):
    predicate = _near_identical if shifted else _original_luma_passes
    return [(distance, row) for distance, row in supporting
            if predicate(feature, row.feature)]


def _shifted_support_count(crop, dx, dy, examples, label_id) -> int:
    shifted = None
    try:
        shifted = _translated_crop(crop, dx, dy)
        feature = _visual.extract_masked_region_feature(shifted, mask_applied=True)
    except ValueError:
        return 0
    finally:
        if shifted is not None:
            shifted.close()
    model = _visual.VisualTeachingModel.fit(examples)
    model.reset()
    prediction = model.observe(0, feature)
    if prediction.status != "supported" or prediction.label_id != label_id:
        return 0
    supporting = _supporting_examples(model, feature, label_id)
    return len(_luma_supported_rows(feature, supporting, shifted=True))


def _calibration_result(crop, feature, prediction, supporting, examples) -> tuple[bool, int]:
    original_count = len(_luma_supported_rows(feature, supporting, shifted=False))
    if original_count >= _visual.MIN_PREDICTION_SUPPORT:
        return True, original_count

    best_single_position_count = original_count
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        shifted_count = _shifted_support_count(
            crop, dx, dy, examples, prediction.label_id,
        )
        best_single_position_count = max(best_single_position_count, shifted_count)
        if shifted_count >= _visual.MIN_PREDICTION_SUPPORT:
            return True, shifted_count
    return False, best_single_position_count


def _empty_item(selection: ScreenReviewSelection, revision: str, *, status: ReviewStatus,
                model_status: ModelStatus | None = None, support_count: int = 0,
                distance: float | None = None,
                review_reason: str | None = None) -> FrameReviewItem:
    return FrameReviewItem(
        slot=selection.slot,
        pixel_region=selection.pixel_region,
        normalized_region=selection.normalized_region,
        model_revision=revision,
        model_status=model_status,
        review_status=status,
        label_id=None,
        confirmed_label=None,
        support_count=support_count,
        distance=distance,
        changed=None,
        review_reason=review_reason,
    )


def analyze_authorized_frame(masked_frame, masks, selections, *, source_generation,
                             frame_id, captured_at_ms) -> FrameReviewSnapshot:
    """Review non-masked regions of one caller-authorized, already-masked frame.

    Authorization and mask application are caller responsibilities. This function
    does not copy or retain the full frame, and never crops a selection intersecting
    an exclusion mask.
    """
    from PIL import Image

    if not isinstance(masked_frame, Image.Image):
        raise ValueError("masked_frame must be a Pillow image")
    frame_size = _frame_size(masked_frame.size)
    source_generation = _integer(source_generation, "source_generation", 0, 2_147_483_647)
    frame_id = _integer(frame_id, "frame_id", 1, 2_147_483_647)
    captured_at_ms = _integer(captured_at_ms, "captured_at_ms", 0, MAX_CAPTURED_AT_MS)
    normalized_masks = _validate_masks(masks, frame_size)
    if not isinstance(selections, (tuple, list)) or not 1 <= len(selections) <= MAX_SELECTIONS:
        raise ValueError(f"selections must contain from 1 through {MAX_SELECTIONS} items")

    prepared = []
    seen_slots = set()
    for selection in selections:
        if not isinstance(selection, ScreenReviewSelection):
            raise ValueError("selections must contain ScreenReviewSelection values")
        if selection.slot in seen_slots:
            raise ValueError("selection slots must be unique")
        seen_slots.add(selection.slot)
        region = _rect(selection.pixel_region, "pixel_region", frame_size)
        if project_region(frame_size, selection.normalized_region) != region:
            raise ValueError("pixel_region does not match the projected normalized_region")
        examples = tuple(selection.model.examples)
        clone = _visual.VisualTeachingModel.fit(examples)
        if selection.normalized_region != clone.normalized_region_anchor:
            raise ValueError("normalized_region must equal the model region anchor")
        revision = _model_revision(examples)
        blocked = any(_intersects(region, mask) for mask in normalized_masks)
        prepared.append((selection, region, examples, clone, revision, blocked))

    output_items = []
    reviewed_regions = []
    supported_regions = []
    for selection, region, examples, model, revision, blocked in prepared:
        if blocked:
            output_items.append(_empty_item(selection, revision, status="blocked"))
            continue

        crop = masked_frame.crop(region)
        reviewed_regions.append(region)
        try:
            try:
                feature = _visual.extract_masked_region_feature(crop, mask_applied=True)
            except ValueError:
                output_items.append(_empty_item(selection, revision, status="unknown"))
                continue

            model.reset()
            prediction = model.observe(0, feature)
            if prediction.status != "supported" or prediction.label_id is None:
                status = prediction.status
                output_items.append(_empty_item(
                    selection, revision, status=status, model_status=status,
                    support_count=0, distance=prediction.distance,
                ))
                continue

            supporting = _supporting_examples(model, feature, prediction.label_id)
            if _has_underresolved_color_detail(crop):
                output_items.append(_empty_item(
                    selection, revision, status="manual_review", model_status="supported",
                    support_count=len(_luma_supported_rows(feature, supporting, shifted=False)),
                    distance=prediction.distance,
                    review_reason="small_color_detail",
                ))
                continue
            calibration_ok, support_count = _calibration_result(
                crop, feature, prediction, supporting, model.examples,
            )
            if not calibration_ok:
                output_items.append(_empty_item(
                    selection, revision, status="manual_review", model_status="supported",
                    support_count=support_count, distance=prediction.distance,
                ))
                continue

            output_items.append(FrameReviewItem(
                slot=selection.slot,
                pixel_region=region,
                normalized_region=selection.normalized_region,
                model_revision=revision,
                model_status="supported",
                review_status="supported",
                label_id=prediction.label_id,
                confirmed_label=prediction.confirmed_label,
                support_count=support_count,
                distance=prediction.distance,
                changed=None,
            ))
            supported_regions.append(region)
        finally:
            crop.close()

    total_pixels = frame_size[0] * frame_size[1]
    masked_pixels = _union_area(normalized_masks)
    visible_pixels = total_pixels - masked_pixels
    reviewed_pixels = _union_area(reviewed_regions)
    supported_pixels = _union_area(supported_regions)
    return FrameReviewSnapshot(
        source_generation=source_generation,
        frame_id=frame_id,
        captured_at_ms=captured_at_ms,
        frame_size=frame_size,
        masks=normalized_masks,
        items=tuple(sorted(output_items, key=lambda item: item.slot)),
        total_pixels=total_pixels,
        masked_pixels=masked_pixels,
        visible_pixels=visible_pixels,
        reviewed_pixels=reviewed_pixels,
        supported_pixels=supported_pixels,
        unreviewed_pixels=visible_pixels - reviewed_pixels,
    )


def compare_authorized_frames(previous: FrameReviewSnapshot,
                              current: FrameReviewSnapshot) -> FrameReviewSnapshot:
    """Return a new current snapshot with changes for matching supported items."""
    if not isinstance(previous, FrameReviewSnapshot) or not isinstance(current, FrameReviewSnapshot):
        raise ValueError("previous and current must be FrameReviewSnapshot values")
    if previous.source_generation != current.source_generation:
        raise ValueError("source_generation changed")
    if current.frame_id <= previous.frame_id:
        raise ValueError("frame_id must strictly increase")
    if current.captured_at_ms <= previous.captured_at_ms:
        raise ValueError("captured_at_ms must strictly increase")
    if previous.frame_size != current.frame_size:
        raise ValueError("frame_size changed")
    if previous.masks != current.masks:
        raise ValueError("masks changed")
    previous_items = {item.slot: item for item in previous.items}
    current_items = {item.slot: item for item in current.items}
    if previous_items.keys() != current_items.keys():
        raise ValueError("project set changed")
    for slot in previous_items:
        old = previous_items[slot]
        new = current_items[slot]
        if (old.pixel_region != new.pixel_region
                or old.normalized_region != new.normalized_region
                or old.model_revision != new.model_revision):
            raise ValueError("project region or example revision changed")
    compared = []
    for item in current.items:
        old = previous_items[item.slot]
        changed = None
        if old.review_status == "supported" and item.review_status == "supported":
            changed = old.label_id != item.label_id
        compared.append(replace(item, changed=changed))
    return replace(current, items=tuple(compared))


@dataclass(frozen=True, slots=True)
class ScreenLabelPair:
    """Supported labels and review statuses for one project across two frames."""

    slot: int
    previous_label: str | None
    current_label: str | None
    previous_status: ReviewStatus
    current_status: ReviewStatus
    changed: bool | None


@dataclass(frozen=True, slots=True)
class ScreenLabelHistory:
    """The two explicit capture times and their per-project label comparisons."""

    previous_frame_id: int
    previous_captured_at_ms: int
    current_frame_id: int
    current_captured_at_ms: int
    pairs: tuple[ScreenLabelPair, ...]


def screen_review_label_history(previous: FrameReviewSnapshot,
                                current: FrameReviewSnapshot) -> ScreenLabelHistory:
    """Describe supported labels after checking the existing frame comparison contract."""
    compared = compare_authorized_frames(previous, current)
    old_by_slot = {item.slot: item for item in previous.items}
    pairs = []
    for item in compared.items:
        old = old_by_slot[item.slot]
        pairs.append(ScreenLabelPair(
            item.slot,
            old.confirmed_label if old.review_status == "supported" else None,
            item.confirmed_label if item.review_status == "supported" else None,
            old.review_status, item.review_status, item.changed,
        ))
    return ScreenLabelHistory(
        previous.frame_id, previous.captured_at_ms, current.frame_id,
        current.captured_at_ms, tuple(pairs),
    )


def _appearance_digest(frame, region: Rect, key: bytes) -> bytes:
    """Hash only visible RGB in one mask-disjoint region using a session key."""
    from PIL import Image

    left, top, right, bottom = region
    digest = hmac.new(key, b"screen-review-appearance-v1", hashlib.sha256)
    for y in range(top, bottom, 64):
        with ExitStack() as stack:
            strip = frame.crop((left, y, right, min(bottom, y + 64)))
            stack.callback(strip.close)
            rgba = strip.convert("RGBA")
            stack.callback(rgba.close)
            black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            stack.callback(black.close)
            composite = Image.alpha_composite(black, rgba)
            stack.callback(composite.close)
            visible = composite.convert("RGB")
            stack.callback(visible.close)
            digest.update(visible.tobytes())
    return digest.digest()


def _patch_digest(pixels, x, y, key):
    """Hash one 16-pixel square within the temporary 32-pixel search area."""
    data = b"".join(pixels[((y + row) * 32 + x) * 3:
                           ((y + row) * 32 + x + 16) * 3] for row in range(16))
    return hmac.digest(key, b"screen-review-local-shift-v1\0" + data, "sha256")


def _patch_has_detail(pixels):
    colors = [tuple(pixels[index:index + 3]) for index in range(0, len(pixels), 3)]
    if len(set(colors)) < 3:
        return False
    luma = [(77 * r + 150 * g + 29 * b) >> 8 for r, g, b in colors]
    edges = sum(abs(luma[y * 16 + x] - luma[y * 16 + x - 1]) >= 24
                for y in range(16) for x in range(1, 16))
    edges += sum(abs(luma[y * 16 + x] - luma[(y - 1) * 16 + x]) >= 24
                 for y in range(1, 16) for x in range(16))
    return max(luma) - min(luma) >= 32 and edges >= 32


def _local_patch_shift(frame, region, key, previous_digest):
    """Compare a central visible patch inside one disjoint authorized region."""
    left, top, right, bottom = region
    if right - left < 32 or bottom - top < 32:
        return None, None
    x = left + (right - left - 32) // 2
    y = top + (bottom - top - 32) // 2
    from PIL import Image

    with ExitStack() as stack:
        crop = frame.crop((x, y, x + 32, y + 32))
        stack.callback(crop.close)
        rgba = crop.convert("RGBA")
        stack.callback(rgba.close)
        black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        stack.callback(black.close)
        composite = Image.alpha_composite(black, rgba)
        stack.callback(composite.close)
        visible = composite.convert("RGB")
        stack.callback(visible.close)
        pixels = visible.tobytes()

    center = b"".join(pixels[((8 + row) * 32 + 8) * 3:
                             ((8 + row) * 32 + 24) * 3] for row in range(16))
    center_digest = _patch_digest(pixels, 8, 8, key) if _patch_has_detail(center) else None
    center_matches = 0
    previous_matches = []
    for dy in range(-8, 9):
        for dx in range(-8, 9):
            digest = _patch_digest(pixels, 8 + dx, 8 + dy, key)
            if center_digest is not None and hmac.compare_digest(digest, center_digest):
                center_matches += 1
            if previous_digest is not None and hmac.compare_digest(digest, previous_digest):
                previous_matches.append((dx, dy))
    baseline = center_digest if center_matches == 1 else None
    shift = previous_matches[0] if len(previous_matches) == 1 else None
    return baseline, shift


class ScreenAppearanceSession:
    """Keep one private, keyed appearance baseline for explicit local reviews.

    The caller supplies a fresh opaque scope token after every source, scope,
    model or selection change, including changes back to a prior value. Clear
    the session on revocation. The authorization callback must check the exact
    current frame and scope. No image or digest is returned.
    """

    __slots__ = ("_key", "_previous", "_scope_token", "_shift_baseline", "_shift_result", "_shift_status")

    def __init__(self):
        self.clear()

    def __reduce_ex__(self, protocol):
        raise TypeError("Screen appearance sessions cannot be serialized")

    def clear(self):
        self._key = None
        self._previous = None
        self._scope_token = None
        self._shift_baseline = None
        self._shift_result = None
        self._shift_status = None

    def displacement_status_for_review(self, snapshot):
        """Return the availability of the current local patch comparison."""
        if self._previous is None or snapshot is not self._previous[0]:
            return None
        return self._shift_status

    def displacement_for_review(self, snapshot):
        """Return the local displacement only for the current review."""
        if self._previous is None or snapshot is not self._previous[0]:
            return None
        return self._shift_result

    def _check_previous_scope(self, frame, masks, selections, source_generation,
                              frame_id, captured_at_ms):
        previous = self._previous[0]
        size = _frame_size(getattr(frame, "size", None))
        if (source_generation != previous.source_generation
                or type(source_generation) is not int
                or type(frame_id) is not int or not previous.frame_id < frame_id <= 2_147_483_647
                or type(captured_at_ms) is not int
                or not previous.captured_at_ms < captured_at_ms <= MAX_CAPTURED_AT_MS
                or size != previous.frame_size or _validate_masks(masks, size) != previous.masks):
            raise ValueError("The reviewed frame scope or capture order changed")
        if (not isinstance(selections, (tuple, list))
                or not 1 <= len(selections) <= MAX_SELECTIONS
                or any(not isinstance(row, ScreenReviewSelection) for row in selections)):
            raise ValueError("The reviewed project selection changed")
        current = tuple(sorted(
            (row.slot, row.pixel_region, row.normalized_region, _model_revision(row.model.examples))
            for row in selections
        ))
        expected = tuple(
            (row.slot, row.pixel_region, row.normalized_region, row.model_revision)
            for row in previous.items
        )
        if current != expected:
            raise ValueError("The reviewed project selection changed")

    def review(self, masked_frame, masks, selections, *, source_generation,
               frame_id, captured_at_ms, scope_token, is_current, include_displacement=False):
        """Review one confirmed frame and return labels and per-slot appearance changes."""
        try:
            if type(include_displacement) is not bool:
                raise ValueError("The local displacement option must be a boolean")
            if type(scope_token) is not object or is_current() is not True:
                raise PermissionError("The confirmed screen review is no longer current")
            if self._scope_token is not scope_token:
                self.clear()
            if self._previous is not None:
                self._check_previous_scope(
                    masked_frame, masks, selections, source_generation, frame_id, captured_at_ms,
                )
            snapshot = analyze_authorized_frame(
                masked_frame, masks, selections, source_generation=source_generation,
                frame_id=frame_id, captured_at_ms=captured_at_ms,
            )
            if is_current() is not True:
                raise PermissionError("The confirmed screen review changed during analysis")
            previous = self._previous
            if previous is not None:
                snapshot = compare_authorized_frames(previous[0], snapshot)
            key = self._key if self._key is not None else secrets.token_bytes(32)
            digests = []
            for item in snapshot.items:
                if is_current() is not True:
                    raise PermissionError("The confirmed screen review changed before comparison")
                digests.append(
                    None if item.review_status == "blocked" else
                    _appearance_digest(masked_frame, item.pixel_region, key)
                )
            digests = tuple(digests)
            if is_current() is not True:
                raise PermissionError("The confirmed screen review changed before publication")
            changes = tuple(
                (item.slot, None if previous is None or digest is None or old is None
                 else not hmac.compare_digest(old, digest))
                for item, digest, old in zip(
                    snapshot.items, digests,
                    previous[1] if previous is not None else (None,) * len(digests),
                    strict=True,
                )
            )
            baseline = shift = shift_status = None
            if include_displacement and len(snapshot.items) == 1:
                item = snapshot.items[0]
                left, top, right, bottom = item.pixel_region
                if item.review_status == "blocked":
                    shift_status = "blocked"
                elif right - left < 32 or bottom - top < 32:
                    shift_status = "too_small"
                else:
                    if is_current() is not True:
                        raise PermissionError("The confirmed screen review changed before patch comparison")
                    baseline, shift = _local_patch_shift(
                        masked_frame, item.pixel_region, key, self._shift_baseline,
                    )
                    if is_current() is not True:
                        raise PermissionError("The confirmed screen review changed during patch comparison")
                    shift_status = ("matched" if shift is not None else
                                    "needs_second" if self._shift_baseline is None and baseline is not None
                                    else "unavailable")
            self._key = key
            self._previous = (snapshot, digests)
            self._scope_token = scope_token
            self._shift_baseline = baseline
            self._shift_result = shift
            self._shift_status = shift_status
            return snapshot, changes
        except Exception:
            self.clear()
            raise


__all__ = [
    "FrameReviewItem",
    "FrameReviewSnapshot",
    "ScreenReviewSelection",
    "ScreenAppearanceSession",
    "analyze_authorized_frame",
    "compare_authorized_frames",
    "screen_review_label_history",
    "project_region",
]

# OpenAI-Codex
