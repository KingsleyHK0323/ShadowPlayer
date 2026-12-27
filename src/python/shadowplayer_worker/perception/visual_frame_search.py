"""Bounded, human-requested search for a taught visual label. OpenAI-Codex_beta35_frame_search."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Callable, Literal

from shadowplayer_worker.perception import visual_screen_review as _review
from shadowplayer_worker.teaching import visual_teaching as _teaching


Rect = tuple[int, int, int, int]
SearchStatus = Literal[
    "supported", "unknown", "conflict", "ambiguous", "blocked",
    "cancelled", "budget_exhausted", "unchanged",
]
SearchLimitReason = Literal["deadline", "candidate_limit", "ranking_limit"]

MAX_CANDIDATES = 1024
MAX_FOOTPRINTS = 32
MAX_FOOTPRINT_SEEDS = 256
MAX_FOOTPRINT_CANDIDATES = MAX_CANDIDATES * 12
MAX_FOOTPRINT_PRESELECT = 32
MAX_QUICK_GRID_CHECKS = 1024
MAX_FOOTPRINT_DESCRIPTORS = 8
MIN_COARSE_SEEDS_FOR_FALLBACK = 4
MAX_FALLBACK_SCANNED_POSITIONS = 4096
MAX_PROTOTYPES = 8
MAX_DESCRIPTOR_CHECKS = 320
SCALES = (0.75, 0.9, 1.0, 1.1, 1.25)
SEARCH_SCALES = (1.0, 0.9, 1.1, 0.75, 1.25)
SCOPED_SEARCH_SCALES = (*SEARCH_SCALES, 0.875, 1.125)
GRID_STRIDE = 4
PAIR_THRESHOLD = 0.78
MIN_PAIRS = 6
MAX_PATCH_PIXELS = 262_144
TARGET_LUMA_WEIGHT = 0.74
TARGET_LUMA_ROUNDING_MARGIN = 0.04


@dataclass(frozen=True, slots=True)
class VisualSearchCoverage:
    frame_width: int
    frame_height: int
    total_pixels: int
    masked_pixels: int
    transparent_pixels: int
    visible_pixels: int
    planned_scales: int
    completed_scales: int
    coarse_positions_scored: int
    refined_positions_scored: int
    descriptor_checks: int
    grid_stride_pixels: int
    scale_factors: tuple[float, ...]
    coarse_grid_exhaustive: bool
    every_pixel_checked: bool
    detail: str
    search_region: Rect | None = None


@dataclass(frozen=True, slots=True)
class VisualSearchResult:
    status: SearchStatus
    region: Rect | None
    label_id: int | None
    support_count: int
    distance: float | None
    margin: float | None
    coverage: VisualSearchCoverage
    elapsed_ms: int
    limit_reason: SearchLimitReason | None = None


def _number(value, name, low, high):
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    value = float(value)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def _rect(value, name, width, height):
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError(f"{name} must be a half-open rectangle")
    if any(type(v) is not int for v in value):
        raise ValueError(f"{name} coordinates must be integers")
    left, top, right, bottom = value
    if left < 0 or top < 0 or left >= right or top >= bottom or right > width or bottom > height:
        raise ValueError(f"{name} must have positive in-frame area")
    return left, top, right, bottom


def _intersection(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _pairs(feature, width, height):
    """Choose spatially spread ordinal comparisons from the taught luminance grid."""
    points = tuple(feature.luma_grid[gy * 24 + gx]
                   for gx, gy in _feature_grid_points(width, height))
    return _ordinal_pairs(points)


def _ordinal_pairs(points):
    ranked = []
    for a in range(len(points)):
        for b in range(a + 1, len(points)):
            delta = points[a] - points[b]
            if abs(delta) >= 18:
                ranked.append((abs(delta), a, b, 1 if delta > 0 else -1))
    ranked.sort(reverse=True)
    counts = [0] * len(points)
    chosen = []
    for _, a, b, sign in ranked:
        if counts[a] >= 2 or counts[b] >= 2:
            continue
        counts[a] += 1
        counts[b] += 1
        chosen.append((a, b, sign))
        if len(chosen) == 10:
            break
    return tuple(chosen)


def _luma_content(width, height):
    fit = min(24 / width, 16 / height)
    content_w = max(1, min(24, int(round(width * fit))))
    content_h = max(1, min(16, int(round(height * fit))))
    return (24 - content_w) // 2, (16 - content_h) // 2, content_w, content_h


def _feature_grid_points(width, height):
    left, top, content_w, content_h = _luma_content(width, height)
    return tuple(
        (max(0, min(23, int(left + u * content_w))),
         max(0, min(15, int(top + v * content_h))))
        for v in (0.16, 0.38, 0.62, 0.84)
        for u in (0.16, 0.38, 0.62, 0.84)
    )


def _source_sample_coords(width, height, *, points=None, reference_size=None):
    left, top, content_w, content_h = _luma_content(*(reference_size or (width, height)))
    scale_x = content_w / width
    scale_y = content_h / height
    if points is None:
        points = _feature_grid_points(width, height)
    offsets = []
    for gx, gy in points:
        x = round((gx + 0.5 - left) / scale_x - 0.5)
        y = round((gy + 0.5 - top) / scale_y - 0.5)
        offsets.append((max(0, min(width - 1, x)), max(0, min(height - 1, y))))
    return tuple(offsets)


def _feature_sample_coords(width, height, stride, frame_width=None, frame_height=None):
    frame_width = width if frame_width is None else frame_width
    frame_height = height if frame_height is None else frame_height
    return _coarse_sample_coords(_source_sample_coords(width, height), stride, frame_width, frame_height)


def _coarse_sample_coords(native, stride, frame_width, frame_height):
    coarse_width = (frame_width + stride - 1) // stride
    coarse_height = (frame_height + stride - 1) // stride
    return tuple((
        max(0, min(coarse_width - 1,
                   round((x + 0.5) * coarse_width / frame_width - 0.5))),
        max(0, min(coarse_height - 1,
                   round((y + 0.5) * coarse_height / frame_height - 0.5))),
    ) for x, y in native)


def _physical_sample_coords(width, height):
    return _source_sample_coords(width, height)


# OpenAI-Codex_SourceCode04: use one contrast-guided layout across the selected area's search stages.
def _scoped_sample_plan(features, anchor_size, scan_size, stride, patch_sizes):
    """Keep the fixed grid when it already samples stable contrast in each prototype."""
    if not patch_sizes:
        return None
    content = (
        _luma_content(*anchor_size),
        *(_luma_content(feature.aspect_ratio_milli, 1000) for feature in features),
    )
    # Restrict centres to shared content and keep a one-cell margin around the
    # neighbour test so that letterbox padding cannot be mistaken for contrast.
    left = max(x for x, _, _, _ in content)
    top = max(y for _, y, _, _ in content)
    right = min(x + w for x, _, w, _ in content)
    bottom = min(y + h for _, y, _, h in content)
    points = tuple((x, y) for y in range(top + 1, bottom - 1) for x in range(left + 1, right - 1))
    if len(points) < 16:
        return None

    bright = dict.fromkeys(points, 0)
    dark = dict.fromkeys(points, 0)
    fixed = _feature_grid_points(*anchor_size)
    fixed_reliable = True
    for feature in features:
        luma = feature.luma_grid
        levels = {}
        for x, y in points:
            index = y * 24 + x
            value = luma[index]
            neighbours = (luma[index - 1], luma[index + 1], luma[index - 24], luma[index + 24])
            levels[x, y] = max(value, min(neighbours)), min(value, max(neighbours))
        floor = min(low for low, _ in levels.values())
        ceiling = max(high for _, high in levels.values())
        span = ceiling - floor
        if span < 18:
            return None
        fixed_bright = fixed_dark = 0
        for point, (low, high) in levels.items():
            if 4 * (high - floor) >= 3 * span:
                bright[point] += 100 * (high - floor) // span
            if 4 * (ceiling - low) >= 3 * span:
                dark[point] += 100 * (ceiling - low) // span
        for point in fixed:
            if point in levels:
                low, high = levels[point]
                fixed_bright += 4 * (high - floor) >= 3 * span
                fixed_dark += 4 * (ceiling - low) >= 3 * span
        fixed_reliable &= (
            fixed_bright >= 2 and fixed_dark >= 2 and len(_pairs(feature, *anchor_size)) >= MIN_PAIRS
        )
    if fixed_reliable:
        return None

    chosen = []
    offsets = {}
    occupied = {size: (set(), set()) for size in patch_sizes}
    for evidence in (bright, dark):
        ranked = sorted((point for point in points if evidence[point]),
                        key=lambda point: (-evidence[point], point[1], point[0]))
        band = []
        for separation in (3, 1):
            for point in ranked:
                if point in offsets or any(
                    max(abs(point[0] - x), abs(point[1] - y)) < separation for x, y in band
                ):
                    continue
                mapped = {}
                for size, (used_native, used_coarse) in occupied.items():
                    native, = _source_sample_coords(*size, points=(point,), reference_size=anchor_size)
                    coarse, = _coarse_sample_coords((native,), stride, *scan_size)
                    if (native in used_native or coarse in used_coarse
                            or coarse[0] >= math.ceil(size[0] / stride)
                            or coarse[1] >= math.ceil(size[1] / stride)):
                        break
                    mapped[size] = (coarse, native)
                if len(mapped) != len(occupied):
                    continue
                for size, (coarse, native) in mapped.items():
                    used_native, used_coarse = occupied[size]
                    used_native.add(native)
                    used_coarse.add(coarse)
                offsets[point] = mapped
                band.append(point)
                if len(band) == 8:
                    break
            if len(band) == 8:
                break
        if len(band) != 8:
            return None
        chosen.extend(band)

    templates = tuple(tuple(feature.luma_grid[y * 24 + x] for x, y in chosen) for feature in features)
    pairs = tuple(_ordinal_pairs(template) for template in templates)
    if any(len(prototype_pairs) < MIN_PAIRS for prototype_pairs in pairs):
        return None
    by_size = {size: tuple(zip(*(offsets[point][size] for point in chosen), strict=True))
               for size in occupied}
    return templates, pairs, by_size


def _sample_correlation(values, template):
    value_mean = sum(values) / len(values)
    template_mean = sum(template) / len(template)
    value_centered = tuple(value - value_mean for value in values)
    template_centered = tuple(value - template_mean for value in template)
    value_energy = sum(value * value for value in value_centered)
    template_energy = sum(value * value for value in template_centered)
    denominator = math.sqrt(value_energy * template_energy)
    if denominator <= 1e-9:
        return -1.0
    correlation = sum(a * b for a, b in zip(
        value_centered, template_centered, strict=True,
    )) / denominator
    return max(-1.0, min(1.0, correlation))


def _luma_distance(first, second):
    """Return the luminance-only lower-bound component of teaching distance."""
    first_mean = sum(first) / len(first)
    second_mean = sum(second) / len(second)
    first_centered = tuple(value - first_mean for value in first)
    second_centered = tuple(value - second_mean for value in second)
    denominator = math.sqrt(2 * (
        sum(value * value for value in first_centered)
        + sum(value * value for value in second_centered)
    ))
    if denominator == 0:
        return 0.0
    return math.sqrt(sum(
        (left - right) ** 2
        for left, right in zip(first_centered, second_centered, strict=True)
    )) / denominator


def _may_reach_target_support(luma_grid, target_grids):
    """Keep candidates whose luminance distance could fit the model's target radius.

    The full teaching distance adds nonnegative chroma and aspect terms to 0.74
    times its luminance term. The small margin covers the quick grid's byte-based
    brightness and contrast normalization before exact feature verification.
    """
    if luma_grid is None:
        return True
    maximum_luma_distance = (
        _teaching.SUPPORT_RADIUS / TARGET_LUMA_WEIGHT
        + TARGET_LUMA_ROUNDING_MARGIN
    )
    return any(
        _luma_distance(luma_grid, target_grid) <= maximum_luma_distance
        for target_grid in target_grids
    )


def _quick_chroma_grid(image, rect):
    """Build the teaching model's 12x8 chroma grid with Pillow resize operations."""
    from PIL import Image

    crop = image.crop(rect)
    resized = canvas = None
    try:
        width, height = crop.size
        histogram = crop.histogram()
        count = width * height
        mean_rgb = tuple(
            round(sum(value * frequency for value, frequency in enumerate(
                histogram[channel * 256:(channel + 1) * 256]
            )) / count)
            for channel in range(3)
        )
        target_width = _teaching.FEATURE_CHROMA_WIDTH
        target_height = _teaching.FEATURE_CHROMA_HEIGHT
        fit = min(target_width / width, target_height / height)
        content_width = max(1, min(target_width, int(round(width * fit))))
        content_height = max(1, min(target_height, int(round(height * fit))))
        resized = crop.resize(
            (content_width, content_height), Image.Resampling.LANCZOS,
        )
        canvas = Image.new("RGB", (target_width, target_height), mean_rgb)
        canvas.paste(resized, ((target_width - content_width) // 2,
                               (target_height - content_height) // 2))
        chroma = []
        # OpenAI-Codex_SourceCode01
        for red, green, blue in _teaching._flattened_pixels(canvas):
            total = red + green + blue
            if total == 0:
                red_chroma = green_chroma = 85
            else:
                red_chroma = round(red * 255 / total)
                green_chroma = round(green * 255 / total)
                if red_chroma + green_chroma > 255:
                    green_chroma = 255 - red_chroma
            chroma.extend((red_chroma, green_chroma))
        return tuple(chroma)
    finally:
        crop.close()
        if resized is not None:
            resized.close()
        if canvas is not None:
            canvas.close()


def _may_reach_target_feature(luma_grid, chroma_grid, rect, target_features):
    """Use the model's nonnegative feature terms as a conservative prefilter."""
    if luma_grid is None or chroma_grid is None:
        return True
    left, top, right, bottom = rect
    aspect = (right - left) / (bottom - top)
    maximum_distance = _teaching.SUPPORT_RADIUS + 0.04
    first_red = chroma_grid[0::2]
    first_green = chroma_grid[1::2]
    first_red_mean = sum(first_red) / len(first_red)
    first_green_mean = sum(first_green) / len(first_green)
    for feature in target_features:
        second_red = feature.chroma_grid[0::2]
        second_green = feature.chroma_grid[1::2]
        second_red_mean = sum(second_red) / len(second_red)
        second_green_mean = sum(second_green) / len(second_green)
        channel_rms = []
        for first_channel, first_mean, second_channel, second_mean in (
            (first_red, first_red_mean, second_red, second_red_mean),
            (first_green, first_green_mean, second_green, second_green_mean),
        ):
            channel_rms.append(math.sqrt(sum(
                ((left_value - first_mean) - (right_value - second_mean)) ** 2
                for left_value, right_value in zip(
                    first_channel, second_channel, strict=True,
                )
            ) / len(first_channel)))
        chroma_shape = sum(channel_rms)
        mean_red_chroma = abs(first_red_mean - second_red_mean)
        aspect_distance = abs(math.log(
            aspect / (feature.aspect_ratio_milli / 1000)
        ))
        distance = (
            TARGET_LUMA_WEIGHT * _luma_distance(luma_grid, feature.luma_grid)
            + 0.18 * min(1.0, chroma_shape / 48)
            + 0.08 * min(1.0, mean_red_chroma / 65)
            + 0.08 * aspect_distance
        )
        if distance <= maximum_distance:
            return True
    return False


def _has_two_distinct_locations(items):
    locations = []
    for _, rect, _ in items:
        if not any(_same_location(rect, previous) for previous in locations):
            locations.append(rect)
            if len(locations) == 2:
                return True
    return False


def _candidate_footprints(seeds, refine_radius):
    """Group coarse hypotheses whose bounded local-search windows intersect."""
    items = tuple(seeds)
    if not items:
        return ()
    parent = list(range(len(items)))
    cell_width = max(1, 2 * refine_radius + 1)
    cell_height = cell_width
    buckets = {}

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def join(first, second):
        first_root, second_root = root(first), root(second)
        if first_root != second_root:
            parent[second_root] = first_root

    for index, (_, rect) in enumerate(items):
        x, y = rect[0], rect[1]
        cell_x, cell_y = x // cell_width, y // cell_height
        for neighbor_x in range(cell_x - 1, cell_x + 2):
            for neighbor_y in range(cell_y - 1, cell_y + 2):
                for other in buckets.get((neighbor_x, neighbor_y), ()):
                    other_rect = items[other][1]
                    if (abs(x - other_rect[0]) <= 2 * refine_radius
                            and abs(y - other_rect[1]) <= 2 * refine_radius):
                        join(index, other)
        buckets.setdefault((cell_x, cell_y), []).append(index)

    groups = {}
    for index, item in enumerate(items):
        groups.setdefault(root(index), []).append(item)
    footprints = [tuple(sorted(group, key=lambda item: (
        -item[0], item[1][1], item[1][0],
    ))) for group in groups.values()]
    footprints.sort(key=lambda group: (
        -group[0][0], min(item[1][1] for item in group),
        min(item[1][0] for item in group),
    ))
    return tuple(footprints)


def _quick_luma_grid(image, rect):
    """Build the teaching model's normalized 24x16 luminance grid with Pillow C ops."""
    from PIL import Image

    crop = image.crop(rect)
    resized = canvas = None
    try:
        width, height = crop.size
        histogram = crop.histogram()
        count = width * height
        total = sum(value * frequency for value, frequency in enumerate(histogram))
        mean_byte = total / count
        mean = mean_byte / 255.0
        if not _teaching.MIN_MEAN_LUMINANCE <= mean <= _teaching.MAX_MEAN_LUMINANCE:
            return None
        second_moment = sum(value * value * frequency
                            for value, frequency in enumerate(histogram)) / count
        contrast = math.sqrt(max(0.0, second_moment - mean_byte * mean_byte)) / 255.0
        if contrast < _teaching.MIN_CONTRAST:
            return None

        fit = min(24 / width, 16 / height)
        content_width = max(1, min(24, int(round(width * fit))))
        content_height = max(1, min(16, int(round(height * fit))))
        resized = crop.resize(
            (content_width, content_height), Image.Resampling.LANCZOS,
        )
        canvas = Image.new("L", (24, 16), round(mean_byte))
        canvas.paste(resized, ((24 - content_width) // 2,
                               (16 - content_height) // 2))
        normalizer = max(contrast, _teaching.MIN_CONTRAST)
        return tuple(
            max(0, min(255, round(128 + max(-3.0, min(3.0,
                (value / 255.0 - mean) / normalizer,
            )) * (127 / 3))))
            for value in canvas.tobytes()
        )
    finally:
        crop.close()
        if resized is not None:
            resized.close()
        if canvas is not None:
            canvas.close()


def _spatially_diverse_candidates(ranked, patch_width, patch_height, limit):
    """Prefer one strong location per target-sized half-cell before filling by score."""
    cell_width = max(1, patch_width // 2)
    cell_height = max(1, patch_height // 2)
    selected = []
    selected_rects = set()
    occupied_cells = set()
    for item in ranked:
        rect = item[1]
        cell = (rect[0] // cell_width, rect[1] // cell_height)
        if cell in occupied_cells:
            continue
        selected.append(item)
        selected_rects.add(rect)
        occupied_cells.add(cell)
        if len(selected) == limit:
            return tuple(selected)
    for item in ranked:
        if item[1] in selected_rects:
            continue
        selected.append(item)
        if len(selected) == limit:
            break
    return tuple(selected)


def _offset_rect(rect, x, y):
    left, top, right, bottom = rect
    return left + x, top + y, right + x, bottom + y


def _coverage(size, masks_pixels, transparent_pixels, counters, completed, *, detail,
              visible_pixels=None, coarse_complete=False, scale_factors=SEARCH_SCALES,
              search_region=None):
    width, height = size
    coarse, refined, checks, stride = counters
    if search_region is None:
        total = width * height
    else:
        left, top, right, bottom = search_region
        total = (right - left) * (bottom - top)
    masked = _review._union_area(masks_pixels)
    visible = (max(0, total - masked - transparent_pixels) if visible_pixels is None
               else max(0, min(total - masked, visible_pixels)))
    return VisualSearchCoverage(
        width, height, total, masked, transparent_pixels, visible,
        len(scale_factors), completed, coarse, refined, checks, stride, scale_factors,
        coarse_complete, False, detail, search_region,
    )


def search_visual_label(
    masked_frame,
    masks,
    model,
    label_id,
    *,
    scope_current,
    original_region=None,
    search_region: Rect | None = None,
    cancelled=None,
    budget_ms=2500,
    clock=time.monotonic,
) -> VisualSearchResult:
    """Search a caller-authorized, already-masked Pillow frame for one taught label.

    The caller attests that the frame belongs to its current authorized paused
    scope and that ``masks`` have already been painted. This function independently
    blacks out masks and transparent pixels before any search sampling. An optional
    search region limits sampling to that unmasked part of the frame. Bounds and
    results use absolute half-open frame coordinates. Results contain no pixels or actions.
    """
    from PIL import Image, ImageDraw

    if scope_current is not True:
        raise PermissionError("A current authorized paused frame is required")
    if not isinstance(model, _teaching.VisualTeachingModel):
        raise ValueError("model must be a fitted VisualTeachingModel")
    _teaching._integer(label_id, "label_id", 1, _teaching.MAX_IDENTIFIER)
    budget_ms = int(_teaching._integer(budget_ms, "budget_ms", 50, 10_000))
    if not callable(clock) or (cancelled is not None and not callable(cancelled)):
        raise ValueError("clock and cancelled must be callable")
    if not isinstance(masked_frame, Image.Image):
        raise ValueError("masked_frame must be a Pillow image")
    frame_size = masked_frame.size
    width, height = frame_size
    if (type(width) is not int or type(height) is not int or width < 1 or height < 1
            or width > _review.MAX_FRAME_DIMENSION or height > _review.MAX_FRAME_DIMENSION
            or width * height > _review.MAX_FRAME_PIXELS):
        raise ValueError("The search frame exceeds safe dimensions")
    if masked_frame.mode not in ("RGB", "RGBA", "L", "LA"):
        raise ValueError("Only RGB, RGBA, L, and LA frames are supported")
    normalized_masks = _review._validate_masks(masks, (width, height))
    anchor_region = _review.project_region((width, height), model.normalized_region_anchor)
    origin = anchor_region if original_region is None else _rect(
        original_region, "original_region", width, height,
    )
    if origin != anchor_region:
        raise ValueError("original_region must match the selected model anchor")
    if ((origin[2] - origin[0]) * (origin[3] - origin[1]) > MAX_PATCH_PIXELS
            or _intersection(origin, anchor_region) is False and original_region is None):
        raise ValueError("original_region exceeds supported patch bounds")
    if any(_intersection(origin, mask) for mask in normalized_masks):
        raise PermissionError("The original region intersects an exclusion mask")
    anchor_width, anchor_height = origin[2] - origin[0], origin[3] - origin[1]
    scan_origin = origin
    scan_masks = normalized_masks
    scale_factors = SEARCH_SCALES
    if search_region is not None:
        # OpenAI-Codex_SourceCode03: keep the taught size in full-frame pixels.
        if type(search_region) is not tuple:
            raise ValueError("search_region must be a half-open rectangle tuple")
        search_region = _rect(search_region, "search_region", width, height)
        left, top, right, bottom = search_region
        width, height = right - left, bottom - top
        if min(width, height) < _teaching.MIN_REGION_DIMENSION:
            raise ValueError("search_region must be at least 16 by 16 pixels")
        if any(_intersection(search_region, mask) for mask in normalized_masks):
            raise PermissionError("The search region intersects an exclusion mask")
        scan_masks = ()
        scale_factors = SCOPED_SEARCH_SCALES
        if left <= origin[0] and top <= origin[1] and origin[2] <= right and origin[3] <= bottom:
            scan_origin = _offset_rect(origin, -left, -top)
        else:
            scan_origin = None

    examples = model.examples
    target_rows = [row for row in examples if row.label_id == label_id]
    if len(target_rows) < _teaching.MIN_PREDICTION_SUPPORT:
        raise ValueError("The requested label has insufficient demonstrated support")
    distinct = tuple(dict.fromkeys(row.feature for row in target_rows))
    prototype_limit_hit = len(distinct) > MAX_PROTOTYPES
    prototypes = distinct[:MAX_PROTOTYPES]
    pairs_by_feature = tuple(_pairs(feature, anchor_width, anchor_height) for feature in prototypes)
    if search_region is None and any(len(pairs) < MIN_PAIRS for pairs in pairs_by_feature):
        raise ValueError("The demonstrated label has too little searchable texture")

    start = _number(clock(), "clock", 0, 1e15)
    last_clock = start
    frame_stride = (GRID_STRIDE if width * height <= 1_000_000
                    else max(1, math.ceil(math.sqrt(width * height / 1_000_000))))
    patch_stride = max(1, min(anchor_width, anchor_height) // 8)
    counters = [0, 0, 0, max(1, min(GRID_STRIDE, frame_stride, patch_stride))]
    stride = counters[3]
    candidates = []
    completed = 0
    transparent_pixels = 0
    safe_luma = gray = alpha = opaque = valid_pixels = None
    source_rgba = visible_rgb = black = None
    pixel_bytes = None
    visible_count = None
    search_frame = masked_frame

    def make_coverage(*, detail, visible_pixels=None, coarse_complete=False):
        return _coverage(
            frame_size, scan_masks, transparent_pixels, counters, completed,
            detail=detail, visible_pixels=visible_pixels, coarse_complete=coarse_complete,
            scale_factors=scale_factors, search_region=search_region,
        )

    # OpenAI-Codex_SourceCode03: a backwards clock is not proof of a deadline.
    deadline_reached = False

    def checkpoint():
        nonlocal last_clock, deadline_reached
        if cancelled is not None and cancelled():
            return "cancelled"
        now = _number(clock(), "clock", 0, 1e15)
        if now < last_clock:
            return "budget_exhausted"
        last_clock = now
        if (now - start) * 1000 >= budget_ms:
            deadline_reached = True
            return "budget_exhausted"
        return None

    def result(status, coverage, elapsed, *, region=None, prediction=None, limit_reason=None):
        if status not in ("supported", "unchanged"):
            region = None
            prediction = None
        elif search_region is not None:
            region = _offset_rect(region, search_region[0], search_region[1])
        return VisualSearchResult(
            status, region,
            prediction.label_id if prediction is not None else None,
            prediction.support_count if prediction is not None else 0,
            prediction.distance if prediction is not None else None,
            prediction.margin if prediction is not None else None,
            coverage, max(0, round(elapsed * 1000)),
            "deadline" if deadline_reached else limit_reason,
        )

    try:
        scoped_samples = None
        if search_region is not None:
            interruption = checkpoint()
            if interruption:
                return result(interruption, make_coverage(detail="interrupted before sample planning"),
                              last_clock - start)
            if not prototype_limit_hit:
                patch_sizes = tuple(dict.fromkeys(
                    (max(16, round(anchor_width * scale)), max(16, round(anchor_height * scale)))
                    for scale in scale_factors
                ))
                fitting_sizes = tuple((w, h) for w, h in patch_sizes
                                      if w <= width and h <= height and w * h <= MAX_PATCH_PIXELS)
                scoped_samples = _scoped_sample_plan(
                    prototypes, (anchor_width, anchor_height), (width, height), stride, fitting_sizes,
                )
                if scoped_samples is not None:
                    scoped_templates, pairs_by_feature, scoped_offsets = scoped_samples
            interruption = checkpoint()
            if interruption:
                return result(interruption, make_coverage(detail="interrupted during sample planning"),
                              last_clock - start)
            if any(len(pairs) < MIN_PAIRS for pairs in pairs_by_feature):
                raise ValueError("The demonstrated label has too little searchable texture")
            search_frame = masked_frame.crop(search_region)
        max_pair_count = max((len(pairs) for pairs in pairs_by_feature), default=1)
        source_rgba = search_frame.convert("RGBA")
        draw_source = ImageDraw.Draw(source_rgba)
        for mask in scan_masks:
            draw_source.rectangle((mask[0], mask[1], mask[2] - 1, mask[3] - 1),
                                  fill=(0, 0, 0, 255))
        if search_frame.mode in ("RGBA", "LA"):
            alpha = source_rgba.getchannel("A")
            alpha_histogram = alpha.histogram()
            transparent_pixels = sum(alpha_histogram[:255])
            opaque = alpha.point(lambda value: 255 if value == 255 else 0)
            if opaque.getbbox() is None:
                coverage = make_coverage(detail="no opaque pixels")
                if search_region is not None:
                    interruption = checkpoint()
                    if interruption:
                        return result(interruption, coverage, last_clock - start)
                return result("unknown", coverage, 0)
        black = Image.new("RGBA", (width, height), (0, 0, 0, 255))
        visible_rgb = Image.alpha_composite(black, source_rgba).convert("RGB")
        black.close()
        black = None
        gray = visible_rgb.convert("L", (0.2126, 0.7152, 0.0722, 0))
        safe_luma = gray.copy()
        if opaque is not None:
            hidden = opaque.point(lambda value: 255 - value)
            try:
                safe_luma.paste(0, (0, 0, width, height), hidden)
            finally:
                hidden.close()
        valid_pixels = Image.new("L", (width, height), 255)
        valid_draw = ImageDraw.Draw(valid_pixels)
        for mask in scan_masks:
            valid_draw.rectangle((mask[0], mask[1], mask[2] - 1, mask[3] - 1), fill=0)
        if opaque is not None:
            hidden = opaque.point(lambda value: 255 - value)
            try:
                valid_pixels.paste(0, (0, 0, width, height), hidden)
            finally:
                hidden.close()
        visible_count = valid_pixels.histogram()[255]
        pixel_bytes = safe_luma.tobytes()

        interruption = checkpoint()
        if interruption:
            cov = make_coverage(
                detail="cancelled during bounded image preparation",
                visible_pixels=visible_count,
            )
            return result(interruption, cov, last_clock - start)
        if prototype_limit_hit:
            cov = make_coverage(
                detail="more than eight distinct taught appearances",
                visible_pixels=visible_count,
            )
            return result("budget_exhausted", cov, last_clock - start)

        # A separate model instance owns the observation clock, preserving the caller's model.
        isolated = _teaching.VisualTeachingModel.fit(examples)
        interruption = checkpoint()
        if interruption:
            cov = make_coverage(
                detail="cancelled during model isolation",
                visible_pixels=visible_count,
            )
            return result(interruption, cov, last_clock - start)
        supported = []
        conflicts = []
        descriptor_checks = 0
        rough_scores = {}
        refined_scores = {}
        refined_target_possible = {}
        quick_grid_checks = 0
        alpha_validity = {}
        verified_seen = set()
        opaque_bounds = opaque.getbbox() if opaque is not None else None

        def verify_candidate(candidate, local_score):
            nonlocal descriptor_checks
            if candidate in verified_seen:
                return None
            verified_seen.add(candidate)
            if descriptor_checks >= MAX_DESCRIPTOR_CHECKS:
                return "descriptor verification bound reached"
            descriptor_checks += 1
            counters[2] = descriptor_checks
            crop = visible_rgb.crop(candidate)
            try:
                try:
                    visual = _teaching.extract_masked_region_feature(
                        crop, mask_applied=True,
                    )
                except ValueError:
                    return None
            finally:
                crop.close()
            isolated.reset()
            try:
                prediction = isolated.observe(0, visual)
            except ValueError:
                return None
            target_distance = min(
                _teaching._feature_distance(visual, row.feature) for row in target_rows
            )
            if (prediction.status == "conflict"
                    and target_distance <= _teaching.SUPPORT_RADIUS):
                conflicts.append((local_score, candidate, prediction))
            elif (prediction.status == "supported"
                  and prediction.label_id == label_id):
                supported.append((local_score, candidate, prediction))
                if _has_two_distinct_locations(supported):
                    return "ambiguous"
            elif (prediction.status == "supported"
                  and target_distance <= _teaching.SUPPORT_RADIUS):
                conflicts.append((local_score, candidate, prediction))
            return None

        def precheck_candidate(candidate):
            nonlocal quick_grid_checks
            if candidate in refined_target_possible:
                return False, refined_target_possible[candidate]
            if quick_grid_checks >= MAX_QUICK_GRID_CHECKS:
                return True, None
            luma_grid = _quick_luma_grid(safe_luma, candidate)
            if luma_grid is None:
                refined_scores[candidate] = -1.0
                refined_target_possible[candidate] = True
            else:
                refined_scores[candidate] = max(
                    _sample_correlation(luma_grid, template)
                    for template in template_grids
                )
                chroma_grid = _quick_chroma_grid(visible_rgb, candidate)
                refined_target_possible[candidate] = _may_reach_target_feature(
                    luma_grid, chroma_grid, candidate, distinct,
                )
            quick_grid_checks += 1
            return False, refined_target_possible[candidate]

        for scale in scale_factors:
            interruption = checkpoint()
            if interruption:
                cov = make_coverage(detail="partial bounded scale scan")
                return result(interruption, cov, last_clock - start)
            patch_w = max(16, round(anchor_width * scale))
            patch_h = max(16, round(anchor_height * scale))
            refine_radius = max(stride, min(8, min(patch_w, patch_h) // 8))
            if patch_w > width or patch_h > height:
                completed += 1
                continue
            if patch_w * patch_h > MAX_PATCH_PIXELS:
                cov = make_coverage(
                    detail="a valid scale exceeds the bounded patch-pixel limit",
                    visible_pixels=visible_count,
                )
                return result("budget_exhausted", cov, last_clock - start)
            if scoped_samples is not None:
                coords, coarse_rank_coords = scoped_offsets[patch_w, patch_h]
                template_points = scoped_templates
            else:
                coords = _feature_sample_coords(patch_w, patch_h, stride, width, height)
                template_points = tuple(
                    tuple(feature.luma_grid[gy * 24 + gx]
                          for gx, gy in _feature_grid_points(patch_w, patch_h))
                    for feature in prototypes
                )
                coarse_rank_coords = _physical_sample_coords(patch_w, patch_h)
            template_grids = tuple(tuple(feature.luma_grid) for feature in prototypes)
            # ImageChops performs each candidate-field comparison in Pillow's C layer.
            from PIL import ImageChops
            coarse_width = (width + stride - 1) // stride
            coarse_height = (height + stride - 1) // stride
            coarse = safe_luma.resize((coarse_width, coarse_height), Image.Resampling.BOX)
            grid_w = max(1, math.ceil(patch_w / stride))
            grid_h = max(1, math.ceil(patch_h / stride))
            required_threshold = 0.9 if max(patch_w, patch_h) >= 128 else PAIR_THRESHOLD
            valid_columns = max(0, coarse_width - grid_w + 1)
            valid_rows = max(0, coarse_height - grid_h + 1)
            scale_candidates = []
            candidate_rects = set()
            counters[0] += valid_columns * valid_rows
            if valid_columns and valid_rows:
                score_map = Image.new("L", coarse.size, 0)
                raw_score_map = Image.new("L", coarse.size, 0)
                shifted_cache = {}
                try:
                    for prototype_pairs in pairs_by_feature:
                        sums = Image.new("L", coarse.size, 0)
                        try:
                            for a, b, sign in prototype_pairs:
                                interruption = checkpoint()
                                if interruption:
                                    cov = make_coverage(
                                        detail="partial bounded pair-map scan",
                                        visible_pixels=visible_count,
                                    )
                                    return result(interruption, cov, last_clock - start)
                                first_offset = coords[a]
                                second_offset = coords[b]
                                first_key = (-first_offset[0], -first_offset[1])
                                second_key = (-second_offset[0], -second_offset[1])
                                if first_key not in shifted_cache:
                                    shifted_cache[first_key] = ImageChops.offset(
                                        coarse, first_key[0], first_key[1],
                                    )
                                if second_key not in shifted_cache:
                                    shifted_cache[second_key] = ImageChops.offset(
                                        coarse, second_key[0], second_key[1],
                                    )
                                left, right = shifted_cache[first_key], shifted_cache[second_key]
                                if sign < 0:
                                    left, right = right, left
                                difference = ImageChops.subtract(left, right, offset=128)
                                binary = difference.point(tuple(1 if value >= 134 else 0
                                                                for value in range(256)))
                                try:
                                    combined = ImageChops.add(sums, binary)
                                    sums.close()
                                    sums = combined
                                finally:
                                    difference.close()
                                    binary.close()
                            fractional = sums.point(tuple(
                                min(255, round(value * 255 / len(prototype_pairs)))
                                for value in range(256)
                            ))
                            try:
                                combined = ImageChops.lighter(raw_score_map, fractional)
                                raw_score_map.close()
                                raw_score_map = combined
                            finally:
                                fractional.close()
                            needed = math.ceil(required_threshold * len(prototype_pairs))
                            hit_map = sums.point(tuple(value if value >= needed else 0
                                                       for value in range(256)))
                            try:
                                combined = ImageChops.lighter(score_map, hit_map)
                                score_map.close()
                                score_map = combined
                            finally:
                                hit_map.close()
                        finally:
                            sums.close()
                    raw = score_map.crop((0, 0, valid_columns, valid_rows)).tobytes()
                    last_x = width - patch_w
                    last_y = height - patch_h
                    for confidence in range(math.ceil(required_threshold * min(
                            len(pairs) for pairs in pairs_by_feature)), max_pair_count + 1):
                        cursor = 0
                        needle = bytes((confidence,))
                        while True:
                            cursor = raw.find(needle, cursor)
                            if cursor < 0:
                                break
                            coarse_x, coarse_y = cursor % valid_columns, cursor // valid_columns
                            x = round(coarse_x * width / coarse_width)
                            y = round(coarse_y * height / coarse_height)
                            if last_x - x < stride:
                                x = last_x
                            if last_y - y < stride:
                                y = last_y
                            rect = (x, y, x + patch_w, y + patch_h)
                            if (rect not in candidate_rects
                                    and not any(_intersection(rect, mask)
                                                for mask in scan_masks)):
                                candidate_rects.add(rect)
                                seed_values = [
                                    pixel_bytes[(y + sy) * width + x + sx]
                                    for sx, sy in coarse_rank_coords
                                ]
                                correlation = max(
                                    _sample_correlation(seed_values, template)
                                    for template in template_points
                                )
                                rank_score = (
                                    0.35 * (confidence / max_pair_count)
                                    + 0.65 * ((correlation + 1.0) / 2.0)
                                )
                                scale_candidates.append((rank_score, rect))
                                if len(scale_candidates) > MAX_CANDIDATES:
                                    cov = make_coverage(
                                        detail="candidate density exceeded bound",
                                        visible_pixels=visible_count,
                                    )
                                    return result(
                                        "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                                    )
                            cursor += 1
                    if len(scale_candidates) < MIN_COARSE_SEEDS_FOR_FALLBACK:
                        fallback_crop = raw_score_map.crop(
                            (0, 0, valid_columns, valid_rows),
                        )
                        try:
                            fallback = fallback_crop.tobytes()
                        finally:
                            fallback_crop.close()
                        fallback_floor = max(0.0, required_threshold - 0.12)
                        first_score = min(255, math.ceil(fallback_floor * 255))
                        scanned = fallback_added = 0
                        for confidence in range(255, first_score - 1, -1):
                            cursor = 0
                            needle = bytes((confidence,))
                            while True:
                                cursor = fallback.find(needle, cursor)
                                if cursor < 0:
                                    break
                                interruption = checkpoint()
                                if interruption:
                                    cov = make_coverage(
                                        detail="partial lower-threshold coarse fallback",
                                        visible_pixels=visible_count,
                                    )
                                    return result(interruption, cov, last_clock - start)
                                scanned += 1
                                if scanned > MAX_FALLBACK_SCANNED_POSITIONS:
                                    cov = make_coverage(
                                        detail="lower-threshold coarse fallback exceeded bound",
                                        visible_pixels=visible_count,
                                    )
                                    return result(
                                        "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                                    )
                                coarse_x, coarse_y = cursor % valid_columns, cursor // valid_columns
                                x = round(coarse_x * width / coarse_width)
                                y = round(coarse_y * height / coarse_height)
                                if last_x - x < stride:
                                    x = last_x
                                if last_y - y < stride:
                                    y = last_y
                                rect = (x, y, x + patch_w, y + patch_h)
                                if (rect not in candidate_rects
                                        and not any(_intersection(rect, mask)
                                                    for mask in scan_masks)):
                                    candidate_rects.add(rect)
                                    seed_values = [
                                        pixel_bytes[(y + sy) * width + x + sx]
                                        for sx, sy in coarse_rank_coords
                                    ]
                                    correlation = max(
                                        _sample_correlation(seed_values, template)
                                        for template in template_points
                                    )
                                    rank_score = (
                                        0.35 * (confidence / 255)
                                        + 0.65 * ((correlation + 1.0) / 2.0)
                                    )
                                    scale_candidates.append((rank_score, rect))
                                    fallback_added += 1
                                    if len(scale_candidates) > MAX_CANDIDATES:
                                        cov = make_coverage(
                                            detail="coarse fallback candidate density exceeded bound",
                                            visible_pixels=visible_count,
                                        )
                                        return result(
                                            "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                                        )
                                if fallback_added >= MAX_CANDIDATES:
                                    cov = make_coverage(
                                        detail="coarse fallback candidate cap reached",
                                        visible_pixels=visible_count,
                                    )
                                    return result(
                                        "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                                    )
                                cursor += 1
                finally:
                    for shifted in shifted_cache.values():
                        shifted.close()
                    score_map.close()
                    raw_score_map.close()
                    coarse.close()
            geometry_rect = None
            # A single opaque content bound is a geometry candidate only when its
            # exact dimensions match this tested scale. It still needs model support.
            if (opaque_bounds is not None
                    and opaque_bounds[2] - opaque_bounds[0] == patch_w
                    and opaque_bounds[3] - opaque_bounds[1] == patch_h
                    and opaque_bounds not in candidate_rects
                    and not any(_intersection(opaque_bounds, mask)
                                for mask in scan_masks)):
                interruption = checkpoint()
                if interruption:
                    cov = make_coverage(detail="interrupted before opaque-bound candidate")
                    return result(interruption, cov, last_clock - start)
                alpha_crop = opaque.crop(opaque_bounds)
                try:
                    bounds_are_opaque = alpha_crop.getextrema() == (255, 255)
                finally:
                    alpha_crop.close()
                if bounds_are_opaque:
                    seed_values = [
                        pixel_bytes[(opaque_bounds[1] + sy) * width
                                    + opaque_bounds[0] + sx]
                        for sx, sy in coarse_rank_coords
                    ]
                    correlation = max(
                        _sample_correlation(seed_values, template)
                        for template in template_points
                    )
                    rank_score = 0.35 + 0.65 * ((correlation + 1.0) / 2.0)
                    scale_candidates.append((rank_score, opaque_bounds))
                    candidate_rects.add(opaque_bounds)
                    geometry_rect = opaque_bounds
            if len(scale_candidates) > MAX_CANDIDATES:
                cov = make_coverage(
                    detail="candidate density exceeded bound after opaque-bound check",
                    visible_pixels=visible_count,
                )
                return result(
                    "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                )

            # Connected coarse seeds share one target-sized local-search footprint.
            scale_candidates.sort(key=lambda item: (-item[0], item[1][1], item[1][0]))
            footprints = _candidate_footprints(
                scale_candidates, refine_radius,
            )
            footprint_overflow = len(footprints) > MAX_FOOTPRINTS
            if len(footprints) > 1:
                for footprint in footprints[:MAX_FOOTPRINTS]:
                    interruption = checkpoint()
                    if interruption:
                        cov = make_coverage(
                            detail="partial coarse-seed verification",
                            visible_pixels=visible_count,
                        )
                        return result(interruption, cov, last_clock - start)
                    local_score, seed_candidate = footprint[0]
                    if any(_intersection(seed_candidate, mask)
                           for mask in scan_masks):
                        continue
                    if opaque is not None:
                        if seed_candidate not in alpha_validity:
                            alpha_crop = opaque.crop(seed_candidate)
                            try:
                                alpha_validity[seed_candidate] = (
                                    alpha_crop.getextrema() == (255, 255)
                                )
                            finally:
                                alpha_crop.close()
                        if not alpha_validity[seed_candidate]:
                            continue
                    quick_bound, target_possible = precheck_candidate(seed_candidate)
                    if quick_bound:
                        cov = make_coverage(
                            detail="24x16 luminance re-rank bound reached during coarse-seed verification",
                            visible_pixels=visible_count,
                        )
                        return result(
                            "budget_exhausted", cov, last_clock - start, limit_reason="ranking_limit",
                        )
                    if not target_possible:
                        continue
                    verification = verify_candidate(seed_candidate, local_score)
                    if verification == "descriptor verification bound reached":
                        cov = make_coverage(
                            detail=verification + " during coarse-seed verification",
                            visible_pixels=visible_count,
                        )
                        return result("budget_exhausted", cov, last_clock - start)
                    if verification == "ambiguous":
                        interruption = checkpoint()
                        cov = make_coverage(
                            detail="two independently supported locations from coarse seeds; remaining scan not completed",
                            visible_pixels=visible_count,
                        )
                        if interruption:
                            return result(interruption, cov, last_clock - start)
                        return result(
                            "conflict" if conflicts else "ambiguous",
                            cov, last_clock - start,
                        )
            for footprint_index, footprint in enumerate(footprints):
                if footprint_index >= MAX_FOOTPRINTS:
                    break
                interruption = checkpoint()
                if interruption:
                    cov = make_coverage(
                        detail="partial spatial footprint scan",
                        visible_pixels=visible_count,
                    )
                    return result(interruption, cov, last_clock - start)
                if len(footprint) > MAX_FOOTPRINT_SEEDS:
                    cov = make_coverage(
                        detail=f"seeds in one footprint exceeded bound ({len(footprint)})",
                        visible_pixels=visible_count,
                    )
                    return result("budget_exhausted", cov, last_clock - start)
                footprint_candidates = set()
                for _, seed_rect in footprint:
                    for dy in range(-refine_radius, refine_radius + 1):
                        for dx in range(-refine_radius, refine_radius + 1):
                            x, y = seed_rect[0] + dx, seed_rect[1] + dy
                            candidate = (x, y, x + patch_w, y + patch_h)
                            if (x < 0 or y < 0 or candidate[2] > width or candidate[3] > height
                                    or any(_intersection(candidate, mask)
                                           for mask in scan_masks)):
                                continue
                            if opaque is not None:
                                if candidate not in alpha_validity:
                                    alpha_crop = opaque.crop(candidate)
                                    try:
                                        alpha_validity[candidate] = (
                                            alpha_crop.getextrema() == (255, 255)
                                        )
                                    finally:
                                        alpha_crop.close()
                                if not alpha_validity[candidate]:
                                    continue
                            footprint_candidates.add(candidate)
                            if len(footprint_candidates) > MAX_FOOTPRINT_CANDIDATES:
                                cov = make_coverage(
                                    detail="candidate positions in one footprint exceeded bound",
                                    visible_pixels=visible_count,
                                )
                                return result(
                                    "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                                )

                ranked_rough = []
                for candidate in footprint_candidates:
                    interruption = checkpoint()
                    if interruption:
                        cov = make_coverage(
                            detail="partial cheap-score pass in footprint",
                            visible_pixels=visible_count,
                        )
                        return result(interruption, cov, last_clock - start)
                    if candidate not in rough_scores:
                        if len(rough_scores) >= MAX_FOOTPRINT_CANDIDATES:
                            cov = make_coverage(
                                detail="bounded native-score count exceeded",
                                visible_pixels=visible_count,
                            )
                            return result(
                                "budget_exhausted", cov, last_clock - start, limit_reason="candidate_limit",
                            )
                        x, y = candidate[0], candidate[1]
                        values = tuple(
                            pixel_bytes[(y + sy) * width + x + sx]
                            for sx, sy in coarse_rank_coords
                        )
                        rough_scores[candidate] = max(
                            0.75 * _sample_correlation(values, template)
                            + 0.25 * sum(
                                1 for a, b, sign in prototype_pairs
                                if (values[a] - values[b]) * sign >= 6
                            ) / len(prototype_pairs)
                            for prototype_pairs, template in zip(
                                pairs_by_feature, template_points, strict=True,
                            )
                        )
                        counters[1] += 1
                    ranked_rough.append((rough_scores[candidate], candidate))
                ranked_rough.sort(key=lambda item: (
                    -item[0], item[1][1], item[1][0],
                ))
                preselected = list(_spatially_diverse_candidates(
                    ranked_rough, patch_w, patch_h, MAX_FOOTPRINT_PRESELECT,
                ))
                preselected_rects = {item[1] for item in preselected}
                if (geometry_rect is not None
                        and geometry_rect in footprint_candidates
                        and geometry_rect not in preselected_rects):
                    geometry_item = next(item for item in ranked_rough
                                         if item[1] == geometry_rect)
                    if len(preselected) == MAX_FOOTPRINT_PRESELECT:
                        preselected[-1] = geometry_item
                    else:
                        preselected.append(geometry_item)

                ranked_local = []
                for _, candidate in preselected:
                    interruption = checkpoint()
                    if interruption:
                        cov = make_coverage(
                            detail="partial 24x16 luminance re-rank",
                            visible_pixels=visible_count,
                        )
                        return result(interruption, cov, last_clock - start)
                    quick_bound, target_possible = precheck_candidate(candidate)
                    if quick_bound:
                        cov = make_coverage(
                            detail="24x16 luminance re-rank bound reached",
                            visible_pixels=visible_count,
                        )
                        return result(
                            "budget_exhausted", cov, last_clock - start, limit_reason="ranking_limit",
                        )
                    if target_possible:
                        ranked_local.append((refined_scores[candidate], candidate))
                ranked_local.sort(key=lambda item: (
                    -item[0], item[1][1], item[1][0],
                ))
                shortlisted = _spatially_diverse_candidates(
                    ranked_local, patch_w, patch_h, MAX_FOOTPRINT_DESCRIPTORS,
                )
                for local_score, candidate in shortlisted:
                    interruption = checkpoint()
                    if interruption:
                        cov = make_coverage(
                            detail="partial descriptor verification",
                            visible_pixels=visible_count,
                        )
                        return result(interruption, cov, last_clock - start)
                    verification = verify_candidate(candidate, local_score)
                    if verification == "descriptor verification bound reached":
                        cov = make_coverage(
                            detail="descriptor verification bound reached",
                            visible_pixels=visible_count,
                        )
                        return result("budget_exhausted", cov, last_clock - start)
                    if verification == "ambiguous":
                        interruption = checkpoint()
                        cov = make_coverage(
                            detail="two independently supported locations; remaining scales not scanned",
                            visible_pixels=visible_count,
                        )
                        if interruption:
                            return result(interruption, cov, last_clock - start)
                        return result(
                            "conflict" if conflicts else "ambiguous",
                            cov, last_clock - start,
                        )
            if footprint_overflow:
                cov = make_coverage(
                    detail=(f"spatial footprint bound reached ({MAX_FOOTPRINTS}); "
                            f"{len(footprints) - MAX_FOOTPRINTS} footprints remain unscanned"),
                    visible_pixels=visible_count,
                )
                return result("budget_exhausted", cov, last_clock - start)
            completed += 1
        counters[2] = descriptor_checks
        interruption = checkpoint()
        if interruption:
            cov = make_coverage(
                detail="partial original-region verification",
                visible_pixels=visible_count,
            )
            return result(interruption, cov, last_clock - start)
        origin_is_opaque = scan_origin is not None
        if origin_is_opaque and opaque is not None:
            origin_alpha = opaque.crop(scan_origin)
            try:
                origin_is_opaque = origin_alpha.getextrema() == (255, 255)
            finally:
                origin_alpha.close()
        if origin_is_opaque:
            if descriptor_checks >= MAX_DESCRIPTOR_CHECKS:
                cov = make_coverage(
                    detail="descriptor verification bound reached at original region",
                    visible_pixels=visible_count,
                )
                return result("budget_exhausted", cov, last_clock - start)
            descriptor_checks += 1
            counters[2] = descriptor_checks
            origin_crop = search_frame.crop(scan_origin)
            try:
                origin_feature = _teaching.extract_masked_region_feature(
                    origin_crop, mask_applied=True,
                )
            except ValueError:
                origin_feature = None
            finally:
                origin_crop.close()
            if origin_feature is not None:
                isolated.reset()
                origin_prediction = isolated.observe(0, origin_feature)
                origin_distance = min(
                    _teaching._feature_distance(origin_feature, row.feature)
                    for row in target_rows
                )
                if (origin_prediction.status == "conflict"
                        and origin_distance <= _teaching.SUPPORT_RADIUS):
                    conflicts.append((1.0, scan_origin, origin_prediction))
                elif (origin_prediction.status == "supported"
                      and origin_prediction.label_id == label_id):
                    supported.append((1.0, scan_origin, origin_prediction))
                elif (origin_prediction.status == "supported"
                      and origin_distance <= _teaching.SUPPORT_RADIUS):
                    conflicts.append((1.0, scan_origin, origin_prediction))
        if search_region is not None and counters[0] == 0:
            coverage_detail = "no search scale fits the selected area"
        else:
            coverage_detail = (
                f"{len(scale_factors)} scales; exhaustive stride lattice, local refinement; not every pixel"
            )
        cov = make_coverage(
            detail=coverage_detail,
            visible_pixels=visible_count,
            coarse_complete=True,
        )
        interruption = checkpoint()
        if interruption:
            cov = make_coverage(
                detail="scan completed but final budget check failed",
                visible_pixels=visible_count,
                coarse_complete=True,
            )
            return result(interruption, cov, last_clock - start)
        elapsed = last_clock - start
        if completed == 0:
            return result("unknown", cov, elapsed)
        # Merge scale-specific boxes for the same physical object, retaining the strongest evidence.
        unique = []
        for item in sorted(supported, key=lambda row: (
            row[2].distance if row[2].distance is not None else math.inf,
            -row[0], row[1][1], row[1][0],
        )):
            if not any(_same_location(item[1], old[1]) for old in unique):
                unique.append(item)
        if conflicts:
            return result("conflict", cov, elapsed)
        if len(unique) > 1:
            return result("ambiguous", cov, elapsed)
        if not unique:
            return result("unknown", cov, elapsed)
        _, region, prediction = unique[0]
        status = "unchanged" if region == scan_origin else "supported"
        return result(status, cov, elapsed, region=region, prediction=prediction)
    finally:
        pixel_bytes = None
        for image in (safe_luma, gray, visible_rgb, source_rgba, black,
                      opaque, alpha, valid_pixels):
            if image is not None:
                image.close()
        if search_frame is not masked_frame:
            search_frame.close()


def _near_rect(first, second, radius):
    return abs(first[0] - second[0]) <= radius and abs(first[1] - second[1]) <= radius


def _same_location(first, second):
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    overlap = max(0, right - left) * max(0, bottom - top)
    area_first = (first[2] - first[0]) * (first[3] - first[1])
    area_second = (second[2] - second[0]) * (second[3] - second[1])
    union = area_first + area_second - overlap
    same_overlap = union > 0 and overlap / union >= 0.5
    width = min(first[2] - first[0], second[2] - second[0])
    height = min(first[3] - first[1], second[3] - second[1])
    centers_close = (
        abs((first[0] + first[2]) - (second[0] + second[2])) <= max(4, width // 4)
        and abs((first[1] + first[3]) - (second[1] + second[3])) <= max(4, height // 4)
    )
    return same_overlap or centers_close
