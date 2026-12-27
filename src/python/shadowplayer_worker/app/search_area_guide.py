"""Plan a smaller visual search area using geometry alone. OpenAI-Codex_SourceCode03."""

from __future__ import annotations

from dataclasses import dataclass

from shadowplayer_worker.perception import visual_screen_review as _screen_review
from shadowplayer_worker.perception.visual_frame_search import MAX_PATCH_PIXELS, SCOPED_SEARCH_SCALES, Rect
from shadowplayer_worker.teaching.visual_teaching import (
    MAX_ASPECT_RATIO, MAX_REGION_DIMENSION, MAX_REGION_PIXELS, MIN_REGION_DIMENSION,
)


@dataclass(frozen=True, slots=True)
class AreaPlan:
    """Selected dimensions, fitting scale count, and an optional smaller area."""

    width: int
    height: int
    fitting_scales: int
    total_scales: int
    narrowed: Rect | None


def plan_search_area(
    bounds: Rect, anchor_size: tuple[int, int], *, masks=(), center: tuple[int, int] | None = None,
) -> AreaPlan:
    """Describe geometric fit and optionally center the suggestion on a frame pixel."""
    if type(bounds) is not tuple:
        raise ValueError("bounds must be a half-open integer rectangle tuple")
    left, top, right, bottom = _screen_review._rect(bounds, "bounds")
    width, height = right - left, bottom - top
    if min(width, height) < MIN_REGION_DIMENSION:
        raise ValueError("bounds must be at least 16 by 16 pixels")
    if center is not None and (
        type(center) is not tuple or len(center) != 2 or any(type(axis) is not int for axis in center)
    ):
        raise ValueError("center must be an integer pixel coordinate tuple")

    if (type(anchor_size) is not tuple or len(anchor_size) != 2
            or any(type(axis) is not int or not MIN_REGION_DIMENSION <= axis <= MAX_REGION_DIMENSION
                   for axis in anchor_size)):
        raise ValueError("anchor_size must contain two supported integer dimensions")
    anchor_width, anchor_height = anchor_size
    if (anchor_width * anchor_height > min(MAX_REGION_PIXELS, MAX_PATCH_PIXELS)
            or max(anchor_size) > MAX_ASPECT_RATIO * min(anchor_size)):
        raise ValueError("anchor_size exceeds the supported patch bounds")

    frame_limit = (_screen_review.MAX_FRAME_DIMENSION, _screen_review.MAX_FRAME_DIMENSION)
    validated_masks = _screen_review._validate_masks(masks, frame_limit)
    rectangles = (bounds, *validated_masks)
    # Reject impossible coordinates without assuming the current frame size.
    _screen_review._frame_size((
        max(rect[2] for rect in rectangles), max(rect[3] for rect in rectangles),
    ))
    if any(_screen_review._intersects(bounds, mask) for mask in validated_masks):
        raise ValueError("bounds intersect an exclusion mask")

    patch_sizes = (
        (max(MIN_REGION_DIMENSION, round(anchor_width * scale)),
         max(MIN_REGION_DIMENSION, round(anchor_height * scale)))
        for scale in SCOPED_SEARCH_SCALES
    )
    fitting_scales = sum(
        patch_width <= width and patch_height <= height and patch_width * patch_height <= MAX_PATCH_PIXELS
        for patch_width, patch_height in patch_sizes
    )

    narrowed = None
    center_in_bounds = center is None or (left <= center[0] < right and top <= center[1] < bottom)
    if fitting_scales and center_in_bounds:
        # The cap is ceil(2.5 * anchor) and leaves room for every fitting scale.
        smaller_width = min(width, max(32, (5 * anchor_width + 1) // 2))
        smaller_height = min(height, max(32, (5 * anchor_height + 1) // 2))
        if (smaller_width, smaller_height) != (width, height):
            if center is None:
                # Put any unmatched outer pixel on the right or bottom.
                inner_left = left + (width - smaller_width) // 2
                inner_top = top + (height - smaller_height) // 2
            else:
                # OpenAI-Codex_SourceCode04: shift the full-sized suggestion inward at an edge.
                inner_left = min(max(center[0] - smaller_width // 2, left), right - smaller_width)
                inner_top = min(max(center[1] - smaller_height // 2, top), bottom - smaller_height)
            narrowed = (inner_left, inner_top, inner_left + smaller_width, inner_top + smaller_height)
    return AreaPlan(width, height, fitting_scales, len(SCOPED_SEARCH_SCALES), narrowed)
