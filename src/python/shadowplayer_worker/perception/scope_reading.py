"""Bounded local image summaries and explicit masked-PNG preparation. OpenAI-Codex_beta_reading. OpenAI-Codex."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from io import BytesIO
import math
import re
import sys
import unicodedata
from typing import Literal, Sequence

# OpenAI-Codex_SourceCode01: direct imports must use the bridge beside this file.
if __package__:
    from . import frame_grid_native
else:
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path

    _bridge_path = Path(__file__).resolve().with_name("frame_grid_native.py")
    _bridge_spec = spec_from_file_location("_shadowplayer_frame_grid_native", _bridge_path)
    if _bridge_spec is None or _bridge_spec.loader is None:
        raise ImportError("The sibling frame grid bridge could not be loaded.")
    frame_grid_native = module_from_spec(_bridge_spec)
    _bridge_spec.loader.exec_module(frame_grid_native)


MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 8192
MAX_IMAGE_PIXELS = 16_000_000
MAX_SCOPE_MASKS = 64
SCOPE_EVIDENCE_THRESHOLD = 0.75
SCENE_KINDS = frozenset({
    "icon", "character", "object", "terrain", "interface", "objective",
    "dialogue", "menu", "status_bar", "event", "unknown",
})
SCENE_REPORTABLE_KINDS = frozenset(SCENE_KINDS - {"unknown"})
SCENE_UNREPORTED_NOTE = (
    "Information not reported by the model may still be present in the image. "
    "An unreported category is not evidence of absence."
)

PixelBox = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class PreparedImage:
    """A sanitized PNG payload and its bounded dimensions."""

    width: int
    height: int
    png_bytes: bytes
    source_width: int
    source_height: int
    resized: bool


@dataclass(frozen=True, slots=True)
class RegionChange:
    """A local grid cell containing only bounds and aggregate change values."""

    row: int
    column: int
    x0: int
    y0: int
    x1: int
    y1: int
    changed_ratio: float
    mean_intensity: float
    changed_pixels: int = 0
    visible_pixels: int = 0


@dataclass(frozen=True, slots=True)
class FrameSummary:
    """A bounded comparison summary that contains no source pixels or paths."""

    width: int
    height: int
    baseline_available: bool
    grid_rows: int
    grid_columns: int
    changed_ratio: float | None
    mean_intensity: float | None
    regions: tuple[RegionChange, ...]
    visible_pixels: int = 0
    changed_pixels: int | None = None
    masked_pixels: int = 0
    threshold: int = 12


@dataclass(frozen=True, slots=True)
class VerifiedObservation:
    """A bounded localization result without recognized text or numeric values."""

    kind: Literal["text", "event"]
    index: int
    source_box: PixelBox
    png_box: PixelBox
    confidence: float
    adoptable: bool
    reasons: tuple[str, ...]
    scene_kind: str = "unknown"


@dataclass(frozen=True, slots=True)
class NumericConflict:
    """Indices of same-field numeric observations that disagree at one location."""

    first_text_index: int
    second_text_index: int


@dataclass(frozen=True, slots=True)
class ScopeReadingVerification:
    """Immutable geometry, confidence, and evidence facts for a parsed response."""

    observations: tuple[VerifiedObservation, ...]
    conflicts: tuple[NumericConflict, ...]
    mask_union_area_px: int
    visible_area_px: int
    observation_union_area_px: int
    unobserved_visible_area_px: int
    png_mask_union_area_px: int
    png_visible_area_px: int
    png_observation_union_area_px: int
    png_unobserved_visible_area_px: int
    evidence_threshold: float
    evidence_sufficient: bool


@dataclass(frozen=True, slots=True)
class SceneEventEvidence:
    """A scene category and its verified boxes without event text or image data."""

    index: int
    scene_kind: str
    status: Literal["located", "needs_review"]
    source_box: PixelBox
    png_box: PixelBox
    confidence: float
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScopeSceneReview:
    """Transient evidence groups for one already-authorized scope-reading result."""

    located: tuple[SceneEventEvidence, ...]
    needs_review: tuple[SceneEventEvidence, ...]
    unreported_kinds: tuple[str, ...]
    unreported_note: str
    verification: ScopeReadingVerification


@dataclass(frozen=True, slots=True)
class SignalReviewEvidence:
    """Geometric evidence for one Signal Catch review, without image or text data."""

    verification: ScopeReadingVerification
    signal_located: bool
    paddle_located: bool
    sufficient: bool
    reasons: tuple[str, ...]


class ScopeMaskIntersectionError(PermissionError):
    """Raised when any response box intersects a masked pixel."""


def _pillow_image_module():
    try:
        from PIL import Image
    except ImportError as error:
        raise RuntimeError("Pillow is required for local image reading") from error
    return Image


def _positive_int(value, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _validate_image(image, *, max_dimension: int, max_pixels: int) -> tuple[int, int]:
    Image = _pillow_image_module()
    max_dimension = _positive_int(max_dimension, "max_dimension")
    max_pixels = _positive_int(max_pixels, "max_pixels")
    if not isinstance(image, Image.Image):
        raise ValueError("An image frame is required")
    try:
        width, height = image.size
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError("The image dimensions are invalid") from error
    if (type(width) is not int or type(height) is not int
            or width <= 0 or height <= 0):
        raise ValueError("The image must have non-zero dimensions")
    if width > max_dimension or height > max_dimension:
        raise ValueError("The image exceeds the maximum dimension")
    if width * height > max_pixels:
        raise ValueError("The image exceeds the maximum pixel count")
    return width, height


def _pixel_only_rgba(image):
    """Copy only decoded pixels and clear RGB hidden under fully transparent pixels."""
    Image = _pillow_image_module()
    rgba = image.convert("RGBA")
    red, green, blue, alpha = rgba.split()
    fully_transparent = alpha.point(lambda value: 255 if value == 0 else 0)
    red.paste(0, mask=fully_transparent)
    green.paste(0, mask=fully_transparent)
    blue.paste(0, mask=fully_transparent)
    channels = Image.merge("RGBA", (red, green, blue, alpha))
    # Image.frombytes creates a new image with no EXIF, ICC, text, or other info.
    clean = Image.frombytes("RGBA", channels.size, channels.tobytes())
    rgba.close()
    fully_transparent.close()
    channels.close()
    red.close()
    green.close()
    blue.close()
    alpha.close()
    return clean


def _encode_png(image) -> bytes:
    with BytesIO() as output:
        image.save(output, format="PNG", optimize=True)
        return output.getvalue()


def _validate_dimensions(size, name: str) -> tuple[int, int]:
    if (not isinstance(size, (tuple, list)) or len(size) != 2
            or type(size[0]) is not int or type(size[1]) is not int
            or size[0] <= 0 or size[1] <= 0):
        raise ValueError(f"{name} must contain positive integer dimensions")
    width, height = size
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise ValueError(f"{name} exceeds the maximum dimension")
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError(f"{name} exceeds the maximum pixel count")
    return width, height


def _validate_masks(masks, width: int, height: int) -> tuple[PixelBox, ...]:
    if not isinstance(masks, Sequence) or isinstance(masks, (str, bytes)):
        raise ValueError("Masks must be a bounded sequence of half-open pixel boxes")
    if len(masks) > MAX_SCOPE_MASKS:
        raise ValueError("Too many masks were supplied")
    validated = []
    for mask in masks:
        if (not isinstance(mask, (tuple, list)) or len(mask) != 4
                or any(type(value) is not int for value in mask)):
            raise ValueError("A mask has invalid pixel bounds")
        x0, y0, x1, y1 = mask
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError("A mask lies outside the source image")
        validated.append((x0, y0, x1, y1))
    return tuple(validated)


def _rect_union_area(boxes: Sequence[PixelBox]) -> int:
    """Return the exact integer-pixel union area of half-open rectangles."""
    if not boxes:
        return 0
    y_edges = sorted({edge for _, y0, _, y1 in boxes for edge in (y0, y1)})
    area = 0
    for y0, y1 in zip(y_edges, y_edges[1:]):
        intervals = sorted(
            (x0, x1) for x0, box_y0, x1, box_y1 in boxes
            if box_y0 < y1 and box_y1 > y0
        )
        if not intervals:
            continue
        covered = 0
        run_start, run_end = intervals[0]
        for start, end in intervals[1:]:
            if start <= run_end:
                run_end = max(run_end, end)
            else:
                covered += run_end - run_start
                run_start, run_end = start, end
        covered += run_end - run_start
        area += covered * (y1 - y0)
    return area


def _project_mask(mask: PixelBox, source_size: tuple[int, int],
                  target_size: tuple[int, int]) -> PixelBox:
    source_width, source_height = source_size
    target_width, target_height = target_size
    x0, y0, x1, y1 = mask
    projected_x0 = x0 * target_width // source_width
    projected_y0 = y0 * target_height // source_height
    projected_x1 = (x1 * target_width + source_width - 1) // source_width
    projected_y1 = (y1 * target_height + source_height - 1) // source_height
    return (
        max(0, projected_x0), max(0, projected_y0),
        min(target_width, projected_x1), min(target_height, projected_y1),
    )


def _project_masks(masks: Sequence[PixelBox], source_size: tuple[int, int],
                   target_size: tuple[int, int]) -> tuple[PixelBox, ...]:
    return tuple(_project_mask(mask, source_size, target_size) for mask in masks)


def _apply_black_masks(image, masks: Sequence[PixelBox], source_size: tuple[int, int]) -> None:
    if not masks:
        return
    from PIL import ImageDraw

    target_size = image.size
    projected_masks = _project_masks(masks, source_size, target_size)
    if _rect_union_area(projected_masks) >= target_size[0] * target_size[1]:
        raise ValueError("The prepared image is fully masked")
    draw = ImageDraw.Draw(image)
    black = (0, 0, 0) if image.mode == "RGB" else (0, 0, 0, 255)
    for x0, y0, x1, y1 in projected_masks:
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=black)


def _snap_scaled_edge(value: float) -> float:
    """Remove tiny binary-float error without erasing subpixel intersections."""
    nearest = round(value)
    tolerance = max(1e-10, math.ulp(value) * 4)
    return float(nearest) if abs(value - nearest) <= tolerance else value


def _normalized_box_to_pixels(bounds, size: tuple[int, int]) -> PixelBox:
    if (not isinstance(bounds, (tuple, list)) or len(bounds) != 4
            or any(type(value) not in (int, float) for value in bounds)):
        raise ValueError("An observation has invalid normalized bounds")
    try:
        x, y, width, height = (float(value) for value in bounds)
    except OverflowError as error:
        raise ValueError("An observation has invalid normalized bounds") from error
    if (not all(math.isfinite(value) for value in (x, y, width, height))
            or x < 0 or y < 0 or width <= 0 or height <= 0
            or x + width > 1 or y + height > 1):
        raise ValueError("An observation has invalid normalized bounds")
    image_width, image_height = size
    left = _snap_scaled_edge(x * image_width)
    top = _snap_scaled_edge(y * image_height)
    right = _snap_scaled_edge((x + width) * image_width)
    bottom = _snap_scaled_edge((y + height) * image_height)
    x0 = max(0, min(image_width, math.floor(left)))
    y0 = max(0, min(image_height, math.floor(top)))
    x1 = max(0, min(image_width, math.ceil(right)))
    y1 = max(0, min(image_height, math.ceil(bottom)))
    if x0 >= x1 or y0 >= y1:
        raise ValueError("An observation has empty pixel bounds")
    return x0, y0, x1, y1


def _boxes_intersect(first: PixelBox, second: PixelBox) -> bool:
    return (max(first[0], second[0]) < min(first[2], second[2])
            and max(first[1], second[1]) < min(first[3], second[3]))


def _near_same_region(first: PixelBox, second: PixelBox) -> bool:
    intersection = max(0, min(first[2], second[2]) - max(first[0], second[0])) * max(
        0, min(first[3], second[3]) - max(first[1], second[1]))
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    union = first_area + second_area - intersection
    return union > 0 and intersection * 10 >= union * 9


def _has_visible_text(value: str) -> bool:
    for character in value:
        category = unicodedata.category(character)
        name = unicodedata.name(character, "")
        if (category[0] in "LNPS" and name != "BRAILLE PATTERN BLANK"
                and not name.endswith(" FILLER")):
            return True
    return False


def _normalized_field(value: str, *, compact: bool = False) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    whitespace_normalized = " ".join(normalized.split())
    normalized_characters = []
    for character in whitespace_normalized:
        category = unicodedata.category(character)
        if category == "Cf":
            continue
        normalized_characters.append(" " if category.startswith("C") else character)
    separated_controls = "".join(normalized_characters)
    if compact:
        return "".join(
            character.casefold() for character in separated_controls
            if unicodedata.category(character)[0] in "LN"
        )
    return " ".join(separated_controls.split()).casefold()


def _decimal_value(value) -> Decimal | None:
    if type(value) not in (str, int, float):
        return None
    try:
        if type(value) is float and not math.isfinite(value):
            return None
        decimal_value = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, OverflowError):
        return None
    return decimal_value if decimal_value.is_finite() else None


_EMBEDDED_NUMBER = re.compile(
    r"(?<![\w.])(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(?![\w.])"
)
_UNIT_ALIASES = {
    "%": "%", "percent": "%", "percentage": "%",
    "point": "point", "points": "point", "pt": "point", "pts": "point",
    "pixel": "px", "pixels": "px", "px": "px",
    "millisecond": "ms", "milliseconds": "ms", "ms": "ms",
    "second": "s", "seconds": "s", "sec": "s", "secs": "s", "s": "s",
    "minute": "min", "minutes": "min", "min": "min", "mins": "min",
    "hour": "h", "hours": "h", "h": "h",
    "hp": "hp", "life": "life", "lives": "life",
    "coin": "coin", "coins": "coin", "item": "item", "items": "item",
    "meter": "m", "meters": "m", "m": "m",
    "kilometer": "km", "kilometers": "km", "km": "km",
    "frame": "frame", "frames": "frame", "fps": "fps",
}


@dataclass(frozen=True, slots=True)
class _NumericField:
    normalized: str
    compact: str


def _numeric_field_descriptor(value: str) -> tuple[_NumericField | None, str | None]:
    normalized = unicodedata.normalize("NFKC", value).translate(
        str.maketrans({"−": "-", "﹣": "-", "＋": "+"}),
    ).strip()
    default_unit = None
    unit_annotation = re.search(r"\(\s*([^()]*)\s*\)\s*$", normalized)
    if unit_annotation is not None:
        candidate_unit = _numeric_unit(unit_annotation.group(1))
        if candidate_unit is not None:
            default_unit = candidate_unit
            normalized = normalized[:unit_annotation.start()].rstrip()
    compact = _normalized_field(normalized, compact=True)
    if not compact:
        return None, default_unit
    name = _normalized_field(normalized.rstrip(" :="))
    return _NumericField(name, compact), default_unit


def _numeric_unit(value: str) -> str | None:
    normalized = unicodedata.normalize("NFKC", value).strip().casefold()
    normalized = normalized.strip(" \t\r\n.,;:：，；。%") if normalized != "%" else "%"
    if not normalized:
        return None
    return _UNIT_ALIASES.get(normalized)


def _numeric_literal(value) -> tuple[Decimal, str | None] | None:
    if type(value) in (int, float):
        number = _decimal_value(value)
        return (number, None) if number is not None else None
    if not isinstance(value, str) or len(value) > 100:
        return None
    normalized = unicodedata.normalize("NFKC", value).translate(
        str.maketrans({"−": "-", "﹣": "-", "＋": "+"}),
    ).strip()
    match = re.fullmatch(
        r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(.*?)",
        normalized,
    )
    if match is None:
        return None
    number = _decimal_value(match.group(1))
    suffix = match.group(2).strip()
    unit = _numeric_unit(suffix)
    if number is None or suffix and unit is None:
        return None
    return number, unit


def _embedded_numeric_claim(text: str):
    normalized = unicodedata.normalize("NFKC", text).translate(
        str.maketrans({"−": "-", "﹣": "-", "＋": "+"}),
    )
    matches = tuple(_EMBEDDED_NUMBER.finditer(normalized))
    if not matches:
        return None, False
    if len(matches) != 1:
        return None, True
    match = matches[0]
    field, prefix_unit = _numeric_field_descriptor(normalized[:match.start()])
    if not field:
        return None, True
    suffix = normalized[match.end():].strip()
    unit = _numeric_unit(suffix)
    number = _decimal_value(match.group("number"))
    if number is None or suffix and unit is None:
        return None, True
    return (field, number, unit or prefix_unit), True


def _structured_numeric_claim(value, *, field: _NumericField | None, default_unit: str | None):
    structured = _numeric_literal(value)
    if structured is None or not field:
        return None
    number, unit = structured
    return field, number, unit or default_unit


def _row_numeric_claims(text: str, value) -> tuple[tuple[_NumericField, Decimal, str | None], ...]:
    embedded, contains_number = _embedded_numeric_claim(text)
    normalized = unicodedata.normalize("NFKC", text).translate(
        str.maketrans({"−": "-", "﹣": "-", "＋": "+"}),
    )
    structured_field, default_unit = _numeric_field_descriptor(normalized)
    full_label_claim = _structured_numeric_claim(
        value, field=structured_field, default_unit=default_unit,
    )
    if contains_number and embedded is None:
        # Ambiguous text is not parsed, but a separately supplied value remains
        # comparable under the complete visible field name.
        return (full_label_claim,) if full_label_claim is not None else ()
    if embedded is not None:
        match = next(_EMBEDDED_NUMBER.finditer(normalized))
        explicit_value = bool(re.search(r"[:=]\s*$", normalized[:match.start()]))
        structured = _structured_numeric_claim(
            value, field=embedded[0], default_unit=embedded[2],
        )
        if explicit_value:
            return tuple(dict.fromkeys((embedded, structured) if structured else (embedded,)))
        if structured is not None:
            if structured[1:] == embedded[1:]:
                # Keep the complete structured label as well as its explicitly
                # confirmed numeric suffix. The complete label preserves rows
                # where recognition omitted a trailing identifier digit.
                return tuple(dict.fromkeys(
                    claim for claim in (embedded, full_label_claim) if claim is not None
                ))
            # Without self-confirmation, retain the complete label so a number
            # such as "1" in "Player 1" is not guessed to be the observed value.
            return (full_label_claim,) if full_label_claim is not None else ()
        return (embedded,)
    if full_label_claim is None:
        return ()
    return (full_label_claim,)


def _same_numeric_field(first: str, second: str) -> bool:
    if first == second:
        return True
    for shorter, longer in ((first, second), (second, first)):
        if (shorter and not shorter[-1].isdigit() and longer.startswith(shorter)
                and longer[len(shorter):].isascii()
                and longer[len(shorter):].isdigit()):
            return True
    return False


def _validate_confidence(value) -> float:
    if type(value) not in (int, float):
        raise ValueError("An observation has invalid confidence")
    try:
        confidence = float(value)
    except OverflowError as error:
        raise ValueError("An observation has invalid confidence") from error
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("An observation has invalid confidence")
    return confidence


def _validate_response_text(value, *, maximum_length: int, message: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= maximum_length:
        raise ValueError(message)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError(message) from error
    return value


def _validate_rows(rows, maximum: int, name: str) -> tuple:
    if (not isinstance(rows, Sequence) or isinstance(rows, (str, bytes))
            or len(rows) > maximum):
        raise ValueError(f"The {name} observations are invalid or exceed their limit")
    return tuple(rows)


# OpenAI-Codex_SourceCode03
def _row_has_conflicting_units(text: str, value) -> bool:
    structured = _numeric_literal(value)
    if structured is None or structured[1] is None:
        return False
    parts = re.split(r"[:=]", unicodedata.normalize("NFKC", text))
    if len(parts) > 2:
        return False
    field, label_unit = _numeric_field_descriptor(parts[0])
    if not field:
        return False
    if len(parts) == 2:
        visible = _numeric_literal(parts[1])
        visible_unit = visible[1] if visible else None
    else:
        embedded, _ = _embedded_numeric_claim(text)
        visible_unit = embedded[2] if embedded else None
    explicit_units = (label_unit, visible_unit)
    supplied_unit = structured[1]
    # Time and distance readings may use different scales. Do not infer a conversion.
    convertible = ({"ms", "s", "min", "h"}, {"m", "km"})
    return any(
        unit is not None and unit != supplied_unit
        and not any(unit in family and supplied_unit in family for family in convertible)
        for unit in explicit_units
    )


def _numeric_conflicts(
    text_rows: Sequence[tuple], source_boxes: Sequence[PixelBox], png_boxes: Sequence[PixelBox],
) -> tuple[NumericConflict, ...]:
    claims = tuple(_row_numeric_claims(text, value) for text, value in text_rows)
    conflicts = {
        (index, index) for index, (text, value) in enumerate(text_rows)
        if _row_has_conflicting_units(text, value)
    }
    for first_index, first_claims in enumerate(claims):
        for second_index in range(first_index, len(claims)):
            same_source_region = _near_same_region(source_boxes[first_index], source_boxes[second_index])
            if not same_source_region and png_boxes[first_index] != png_boxes[second_index]:
                continue
            # A shared PNG box alone is enough only for the same normalized field.
            if any(
                (first_field.normalized == second_field.normalized
                 or same_source_region
                 and _same_numeric_field(first_field.compact, second_field.compact))
                and first_unit == second_unit and first_number != second_number
                for first_field, first_number, first_unit in first_claims
                for second_field, second_number, second_unit in claims[second_index]
            ):
                conflicts.add((first_index, second_index))
    return tuple(NumericConflict(first, second) for first, second in sorted(conflicts))


def verify_scope_reading(
    text_rows,
    event_rows,
    *,
    source_size: tuple[int, int],
    png_size: tuple[int, int],
    masks: Sequence[PixelBox] = (),
) -> ScopeReadingVerification:
    """Verify parsed text/event bounds against the exact masked request geometry.

    Normalized boxes are projected independently to source and encoded PNG sizes
    using outward half-open rounding. Any mask intersection rejects the response.
    Returned observations contain no recognized strings or numeric values.
    """
    source_size = _validate_dimensions(source_size, "source_size")
    png_size = _validate_dimensions(png_size, "png_size")
    source_width, source_height = source_size
    masks = _validate_masks(masks, source_width, source_height)
    png_masks = _project_masks(masks, source_size, png_size)
    source_area = source_width * source_height
    png_area = png_size[0] * png_size[1]
    mask_area = _rect_union_area(masks)
    png_mask_area = _rect_union_area(png_masks)
    if mask_area >= source_area or png_mask_area >= png_area:
        raise ValueError("The selected image is fully masked")

    text_rows = _validate_rows(text_rows, 32, "text")
    event_rows = _validate_rows(event_rows, 24, "event")
    verified_parts = []
    source_boxes = []
    png_boxes = []
    raw_text = []
    for index, row in enumerate(text_rows):
        recognized = _validate_response_text(
            getattr(row, "text", None), maximum_length=500,
            message="A text observation is invalid",
        )
        language = _validate_response_text(
            getattr(row, "language", None), maximum_length=24,
            message="A text observation is invalid",
        )
        if len(language) < 2:
            raise ValueError("A text observation is invalid")
        confidence = _validate_confidence(getattr(row, "confidence", None))
        value = getattr(row, "value", None)
        if (value is not None
                and (type(value) not in (str, int, float)
                     or isinstance(value, str) and len(value) > 100
                     or type(value) is int and value.bit_length() > 333
                     or type(value) is float and not math.isfinite(value))):
            raise ValueError("A text observation is invalid")
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as error:
                raise ValueError("A text observation is invalid") from error
        bounds = getattr(row, "bounds", None)
        source_box = _normalized_box_to_pixels(bounds, source_size)
        png_box = _normalized_box_to_pixels(bounds, png_size)
        if any(_boxes_intersect(source_box, mask) for mask in masks) or any(
                _boxes_intersect(png_box, mask) for mask in png_masks):
            raise ScopeMaskIntersectionError("An observation intersects a masked region")
        reasons = []
        if not _has_visible_text(recognized):
            reasons.append("blank-content")
        if confidence < SCOPE_EVIDENCE_THRESHOLD:
            reasons.append("low-confidence")
        verified_parts.append(("text", index, source_box, png_box, confidence, reasons, "unknown"))
        source_boxes.append(source_box)
        png_boxes.append(png_box)
        raw_text.append((recognized, value))

    source_event_boxes = []
    png_event_boxes = []
    for index, row in enumerate(event_rows):
        name = _validate_response_text(
            getattr(row, "name", None), maximum_length=100,
            message="A UI event is invalid",
        )
        meaning = _validate_response_text(
            getattr(row, "meaning", None), maximum_length=500,
            message="A UI event is invalid",
        )
        order = getattr(row, "order", None)
        if type(order) is not int or order != index:
            raise ValueError("A UI event is invalid")
        confidence = _validate_confidence(getattr(row, "confidence", None))
        scene_kind = getattr(row, "scene_kind", "unknown")
        if type(scene_kind) is not str or scene_kind not in SCENE_KINDS:
            raise ValueError("A UI event category is invalid")
        bounds = getattr(row, "bounds", None)
        source_box = _normalized_box_to_pixels(bounds, source_size)
        png_box = _normalized_box_to_pixels(bounds, png_size)
        if any(_boxes_intersect(source_box, mask) for mask in masks) or any(
                _boxes_intersect(png_box, mask) for mask in png_masks):
            raise ScopeMaskIntersectionError("An observation intersects a masked region")
        reasons = []
        if not _has_visible_text(name) or not _has_visible_text(meaning):
            reasons.append("blank-content")
        if confidence < SCOPE_EVIDENCE_THRESHOLD:
            reasons.append("low-confidence")
        verified_parts.append(("event", index, source_box, png_box, confidence, reasons, scene_kind))
        source_event_boxes.append(source_box)
        png_event_boxes.append(png_box)

    conflicts = _numeric_conflicts(raw_text, source_boxes, png_boxes)
    conflicted_indices = {
        index for conflict in conflicts
        for index in (conflict.first_text_index, conflict.second_text_index)
    }
    observations = []
    for kind, index, source_box, png_box, confidence, reasons, scene_kind in verified_parts:
        if kind == "text" and index in conflicted_indices:
            reasons.append("numeric-conflict")
        observations.append(VerifiedObservation(
            kind, index, source_box, png_box, confidence, not reasons, tuple(reasons), scene_kind,
        ))

    all_source_boxes = tuple(source_boxes + source_event_boxes)
    all_png_boxes = tuple(png_boxes + png_event_boxes)
    observed_area = _rect_union_area(all_source_boxes)
    png_observed_area = _rect_union_area(all_png_boxes)
    visible_area = source_area - mask_area
    png_visible_area = png_area - png_mask_area
    evidence_sufficient = not conflicts and any(
        observation.adoptable for observation in observations
    )
    return ScopeReadingVerification(
        tuple(observations), conflicts, mask_area, visible_area,
        observed_area, visible_area - observed_area,
        png_mask_area, png_visible_area, png_observed_area,
        png_visible_area - png_observed_area,
        SCOPE_EVIDENCE_THRESHOLD, evidence_sufficient,
    )


def review_scope_reading_scene(
    result,
    *,
    source_size: tuple[int, int],
    png_size: tuple[int, int],
    masks: Sequence[PixelBox] = (),
) -> ScopeSceneReview:
    """Classify one current result's event rows using the existing geometry checks.

    Call only after the UI has confirmed that this exact result belongs to the
    current authorized request, frame, source, scope, and mask set. The returned
    report contains indices and bounded evidence only. It does not retain names,
    meanings, pixel data, request details, or frame identity.
    """
    if getattr(result, "modality", None) != "scope_reading":
        raise ValueError("The result is not a general scope-reading response")
    text_rows = getattr(result, "text", None)
    event_rows = getattr(result, "events", None)
    if type(text_rows) is not tuple or type(event_rows) is not tuple:
        raise ValueError("The scope-reading result is invalid")
    verification = verify_scope_reading(
        text_rows, event_rows, source_size=source_size, png_size=png_size, masks=masks,
    )
    kinds_by_location: dict[tuple[str, PixelBox], dict[str, set[int]]] = {}
    for observation in verification.observations:
        if observation.kind != "event" or observation.scene_kind == "unknown":
            continue
        for coordinate_space, box in (
                ("source", observation.source_box), ("png", observation.png_box)):
            kinds_by_location.setdefault((coordinate_space, box), {}).setdefault(
                observation.scene_kind, set(),
            ).add(observation.index)
    ambiguous_scene_indices = set()
    for category_indices in kinds_by_location.values():
        if len(category_indices) > 1:
            for indices in category_indices.values():
                ambiguous_scene_indices.update(indices)

    by_key = {(item.kind, item.index): item for item in verification.observations}
    event_overrides: dict[int, VerifiedObservation] = {}
    located = []
    needs_review = []
    reported_kinds = set()
    for index in range(len(event_rows)):
        item = by_key.get(("event", index))
        if item is None:
            raise ValueError("The scope-reading result has no verified event location")
        scene_kind = item.scene_kind
        if type(scene_kind) is not str or scene_kind not in SCENE_KINDS:
            raise ValueError("The scope-reading result has an invalid scene category")
        reasons = list(item.reasons)
        if scene_kind != "unknown":
            reported_kinds.add(scene_kind)
        if scene_kind == "unknown":
            reasons.append("unknown-category")
        if index in ambiguous_scene_indices:
            reasons.append("same-box-category-conflict")
        if verification.conflicts:
            reasons.append("numeric-conflict-blocks-positive-review")
        status = (
            "located"
            if (scene_kind != "unknown" and item.adoptable
                and index not in ambiguous_scene_indices and not verification.conflicts)
            else "needs_review"
        )
        record = SceneEventEvidence(
            index, scene_kind, status, item.source_box, item.png_box,
            item.confidence, tuple(reasons),
        )
        (located if status == "located" else needs_review).append(record)
        # OpenAI-Codex_SourceCode03: carry scene review decisions into the pixel view and locator.
        if status == "needs_review" and (item.adoptable or item.reasons != record.reasons):
            event_overrides[index] = replace(item, adoptable=False, reasons=record.reasons)

    if event_overrides:
        observations = tuple(
            event_overrides.get(item.index, item) if item.kind == "event" else item
            for item in verification.observations
        )
        verification = replace(
            verification,
            observations=observations,
            evidence_sufficient=not verification.conflicts and any(
                item.adoptable for item in observations
            ),
        )
    unreported_kinds = tuple(sorted(SCENE_REPORTABLE_KINDS - reported_kinds))
    return ScopeSceneReview(
        tuple(located), tuple(needs_review), unreported_kinds,
        SCENE_UNREPORTED_NOTE, verification,
    )


def verify_signal_review_evidence(
    text_rows, event_rows, *, signal_box: PixelBox, paddle_box: PixelBox,
    source_size: tuple[int, int], png_size: tuple[int, int], masks: Sequence[PixelBox] = (),
) -> SignalReviewEvidence:
    """Check named events against marker bounds measured on the same authorized frame.

    The caller must establish request and frame identity before using this result.
    Geometry can establish overlap with visible markers, not the correctness of advice.
    """
    if (_validate_dimensions(source_size, "source_size") != (480, 300)
            or _validate_dimensions(png_size, "png_size") != (480, 300)):
        raise ValueError("Signal review requires the original 480 by 300 canvas")
    markers = _validate_masks((signal_box, paddle_box), 480, 300)
    masks = _validate_masks(masks, 480, 300)
    if any(_boxes_intersect(marker, mask) for marker in markers for mask in masks):
        raise ScopeMaskIntersectionError("A marker intersects a masked region")
    events = _validate_rows(event_rows, 24, "event")
    verified = verify_scope_reading(
        text_rows, events, source_size=source_size, png_size=png_size, masks=masks,
    )
    event_observations = {item.index: item for item in verified.observations if item.kind == "event"}
    names = tuple(getattr(event, "name", None) for event in events)
    reasons = []
    if any(name not in ("signal", "paddle") for name in names):
        reasons.append("unknown-event")
    if verified.conflicts:
        reasons.append("numeric-conflict")

    def matches(box, marker):
        x0, y0, x1, y1 = box
        left, top, right, bottom = marker
        def contains_center(bounds, marker_bounds):
            a, b, c, d = bounds
            l, t, r, s = marker_bounds
            return 2 * a <= l + r < 2 * c and 2 * b <= t + s < 2 * d

        if not contains_center(box, marker):
            return False
        expanded = (max(0, left - 2), max(0, top - 2),
                    min(480, right + 2), min(300, bottom + 2))
        a, b, c, d = expanded
        intersection = max(0, min(x1, c) - max(x0, a)) * max(0, min(y1, d) - max(y0, b))
        union = (x1 - x0) * (y1 - y0) + (c - a) * (d - b) - intersection
        return 2 * intersection >= union

    located = []
    for role, marker in (("signal", markers[0]), ("paddle", markers[1])):
        indices = [index for index, name in enumerate(names) if name == role]
        valid = (len(indices) == 1 and event_observations[indices[0]].adoptable
                 and matches(event_observations[indices[0]].source_box, marker))
        located.append(valid)
        if not valid:
            reasons.append(f"{role}-not-located")
    if (all(located) and event_observations[names.index("signal")].source_box
            == event_observations[names.index("paddle")].source_box):
        reasons.append("roles-mixed")
    return SignalReviewEvidence(verified, located[0], located[1], not reasons, tuple(reasons))


def _resized_dimensions(width: int, height: int, factor: float) -> tuple[int, int]:
    new_width = max(1, int(width * factor))
    new_height = max(1, int(height * factor))
    if new_width == width and width > 1:
        new_width -= 1
    if new_height == height and height > 1:
        new_height -= 1
    return new_width, new_height


def prepare_masked_png(
    masked_image,
    *,
    mask_applied: Literal[True],
    masks: Sequence[PixelBox] = (),
    max_bytes: int = MAX_IMAGE_BYTES,
    max_dimension: int = MAX_IMAGE_DIMENSION,
    max_pixels: int = MAX_IMAGE_PIXELS,
) -> PreparedImage:
    """Prepare only an explicitly selected, already-masked image for vision.

    The required mask_applied attestation makes the caller's precondition explicit;
    it does not inspect or prove that a mask was applied. The caller must pass the
    exact post-mask frame selected by the upper-layer send flow. This function writes
    no files and performs no network access. Oversized encodings are proportionally
    downscaled; the original image object is never modified or persisted.
    """
    if mask_applied is not True:
        raise PermissionError("Only an already-masked frame can be prepared")
    max_bytes = _positive_int(max_bytes, "max_bytes")
    width, height = _validate_image(
        masked_image, max_dimension=max_dimension, max_pixels=max_pixels,
    )
    masks = _validate_masks(masks, width, height)
    if masks and _rect_union_area(masks) >= width * height:
        raise ValueError("The prepared image is fully masked")
    current = _pixel_only_rgba(masked_image)
    try:
        _apply_black_masks(current, masks, (width, height))
        png_bytes = _encode_png(current)
        resized = False
        while len(png_bytes) > max_bytes:
            current_width, current_height = current.size
            if current_width == 1 and current_height == 1:
                raise ValueError("The sanitized PNG cannot fit within max_bytes")
            factor = min(0.9, math.sqrt(max_bytes / len(png_bytes)) * 0.9)
            new_size = _resized_dimensions(current_width, current_height, factor)
            if new_size == current.size:
                raise ValueError("The sanitized PNG cannot fit within max_bytes")
            reduced = current.resize(new_size, _pillow_image_module().Resampling.LANCZOS)
            try:
                reduced_clean = _pixel_only_rgba(reduced)
            finally:
                reduced.close()
            current.close()
            current = reduced_clean
            _apply_black_masks(current, masks, (width, height))
            png_bytes = _encode_png(current)
            resized = True
        output_width, output_height = current.size
        return PreparedImage(
            output_width, output_height, png_bytes, width, height, resized,
        )
    finally:
        current.close()


# OpenAI-Codex_SourceCode04: Summary-only conversion keeps metadata out of the result.
def _summary_composited_rgb(image, masks):
    """Return the masked, black-composited RGB pixels used by frame summaries."""
    Image = _pillow_image_module()
    rgb = None
    try:
        with ExitStack() as cleanup:
            source = image
            if image.mode in ("P", "PA"):
                # Palette transparency conversion can update the source palette.
                source = image.copy()
                cleanup.callback(source.close)
            rgba = source.convert("RGBA")
            if rgba is source:
                rgba = source.copy()
            cleanup.callback(rgba.close)
            # Decode palette and color-key transparency before discarding info.
            rgba.info = {}
            _apply_black_masks(rgba, masks, image.size)
            background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            cleanup.callback(background.close)
            composited = Image.alpha_composite(background, rgba)
            cleanup.callback(composited.close)
            rgb = composited.convert("RGB")
            rgb.info = {}
        return rgb
    except BaseException:
        if rgb is not None:
            rgb.close()
        raise


# OpenAI-Codex_SourceCode04: Only plain, metadata-free RGB uses the direct path.
def _summary_visible_rgb(image, masks):
    Image = _pillow_image_module()
    if (type(image) is not Image.Image or image.mode != "RGB"
            or type(image.info) is not dict or image.info):
        return _summary_composited_rgb(image, masks)

    rgb = image.copy()
    if rgb is image:
        raise ValueError("The summary image could not be copied")
    try:
        rgb.info = {}
        _apply_black_masks(rgb, masks, image.size)
        return rgb
    except BaseException:
        rgb.close()
        raise


def _visible_rgb(image):
    """Composite alpha on black so RGB hidden beneath zero alpha cannot affect diffs."""
    Image = _pillow_image_module()
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
    composited = Image.alpha_composite(background, rgba)
    try:
        return composited.convert("RGB")
    finally:
        rgba.close()
        background.close()
        composited.close()


def _validate_grid(value, name: str) -> int:
    if type(value) is not int or value <= 0 or value > 64:
        raise ValueError(f"{name} must be an integer from 1 through 64")
    return value


def _grid_visible_areas(
    width: int, height: int, rows: int, columns: int, masks: Sequence[PixelBox],
) -> tuple[int, ...]:
    """Compute exact per-cell visible areas from bounded half-open mask geometry."""
    x_edges = [column * width // columns for column in range(columns + 1)]
    areas = []
    for row in range(rows):
        top, bottom = row * height // rows, (row + 1) * height // rows
        row_masks = [box for box in masks if box[1] < bottom and box[3] > top]
        edges = sorted({top, bottom} | {
            edge for _, y0, _, y1 in row_masks for edge in (y0, y1)
            if top < edge < bottom
        })
        row_areas = [(x_edges[col + 1] - x_edges[col]) * (bottom - top)
                     for col in range(columns)]
        for y0, y1 in zip(edges, edges[1:]):
            intervals = sorted((x0, x1) for x0, start, x1, end in row_masks
                               if start < y1 and end > y0)
            merged = []
            for start, end in intervals:
                if merged and start <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                else:
                    merged.append((start, end))
            col = 0
            for start, end in merged:
                while col < columns and x_edges[col + 1] <= start:
                    col += 1
                while col < columns and x_edges[col] < end:
                    covered = min(x_edges[col + 1], end) - max(x_edges[col], start)
                    row_areas[col] -= covered * (y1 - y0)
                    if x_edges[col + 1] >= end:
                        break
                    col += 1
        areas.extend(row_areas)
    return tuple(areas)


def _validate_native_grid_counts(counts, areas: tuple[int, ...], threshold: int) -> None:
    """Reject malformed or inconsistent native results without rescanning pixels."""

    def invalid():
        raise frame_grid_native.NativeGridError("The native frame grid returned invalid counts")

    if type(counts) is not tuple or len(counts) != len(areas):
        invalid()
    for cell, area in zip(counts, areas):
        if (type(cell) is not tuple or len(cell) != 3
                or any(type(value) is not int for value in cell)):
            invalid()
        visible, changed, intensity = cell
        if (visible != area or not 0 <= changed <= visible
                or not changed * (threshold + 1) <= intensity
                <= changed * 255 + (visible - changed) * threshold):
            invalid()


def summarize_frame_changes(
    previous,
    current,
    *,
    grid_rows: int = 8,
    grid_columns: int = 8,
    threshold: int = 12,
    masks: Sequence[PixelBox] = (),
) -> FrameSummary:
    """Summarize changes only over visible pixels in same-sized local frames."""
    from PIL import ImageChops, ImageStat

    width, height = _validate_image(
        current, max_dimension=MAX_IMAGE_DIMENSION, max_pixels=MAX_IMAGE_PIXELS,
    )
    rows = min(_validate_grid(grid_rows, "grid_rows"), height)
    columns = min(_validate_grid(grid_columns, "grid_columns"), width)
    if type(threshold) is not int or threshold < 0 or threshold > 254:
        raise ValueError("threshold must be an integer from 0 through 254")
    masks = _validate_masks(masks, width, height)
    mask_area = _rect_union_area(masks)
    visible_pixels = width * height - mask_area
    if visible_pixels <= 0:
        raise ValueError("The compared frame is fully masked")
    if previous is None:
        return FrameSummary(
            width, height, False, rows, columns, None, None, (),
            visible_pixels, None, mask_area, threshold,
        )

    previous_width, previous_height = _validate_image(
        previous, max_dimension=MAX_IMAGE_DIMENSION, max_pixels=MAX_IMAGE_PIXELS,
    )
    if (previous_width, previous_height) != (width, height):
        raise ValueError("The previous and current frame dimensions must match")

    before = _summary_visible_rgb(previous, masks)
    after = difference = max_channel_difference = visible_mask = None
    try:
        after = _summary_visible_rgb(current, masks)
        difference = ImageChops.difference(before, after)
        # OpenAI-Codex_SourceCode04: Release owned images once their output exists.
        before.close()
        before = None
        after.close()
        after = None
        red, green, blue = difference.split()
        red_green = None
        try:
            difference.close()
            difference = None
            red_green = ImageChops.lighter(red, green)
            max_channel_difference = ImageChops.lighter(red_green, blue)
        finally:
            red.close()
            green.close()
            blue.close()
            if red_green is not None:
                red_green.close()
        # OpenAI-Codex_SourceCode04: Allocate a Pillow mask only when needed.
        if masks:
            visible_mask = _pillow_image_module().new("L", (width, height), 255)
            from PIL import ImageDraw

            draw = ImageDraw.Draw(visible_mask)
            for x0, y0, x1, y1 in masks:
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=0)

        native_counts = None
        if frame_grid_native.native_available():
            native_counts = frame_grid_native.grid_counts(
                max_channel_difference.tobytes(),
                visible_mask.tobytes() if visible_mask is not None else b"\xff" * (width * height),
                width, height, rows, columns, threshold,
            )
        elif getattr(sys, "frozen", False):
            raise frame_grid_native.NativeGridError("The native frame grid is unavailable")
        if native_counts is None and visible_mask is None:
            visible_mask = _pillow_image_module().new("L", (width, height), 255)
        if native_counts is not None:
            areas = _grid_visible_areas(width, height, rows, columns, masks)
            if sum(areas) != visible_pixels:
                raise frame_grid_native.NativeGridError("The frame grid mask area is inconsistent")
            _validate_native_grid_counts(native_counts, areas, threshold)

        regions = []
        changed_pixels = 0
        intensity_total = 0.0
        for row in range(rows):
            y0 = row * height // rows
            y1 = (row + 1) * height // rows
            for column in range(columns):
                x0 = column * width // columns
                x1 = (column + 1) * width // columns
                bounds = (x0, y0, x1, y1)
                if native_counts is None:
                    cell_visible = visible_mask.crop(bounds)
                    visible_count = cell_visible.histogram()[255]
                    if not visible_count:
                        cell_visible.close()
                        continue
                    cell = max_channel_difference.crop(bounds)
                    changed_mask = cell.point(
                        lambda value: 255 if value > threshold else 0,
                    )
                    try:
                        cell_changed = changed_mask.histogram(mask=cell_visible)[255]
                        mean_intensity = (
                            ImageStat.Stat(cell, mask=cell_visible).mean[0] / 255.0
                        )
                    finally:
                        changed_mask.close()
                        cell_visible.close()
                        cell.close()
                else:
                    visible_count, cell_changed, intensity_sum = native_counts[row * columns + column]
                    if not visible_count:
                        continue
                    mean_intensity = (intensity_sum / visible_count) / 255.0
                intensity_total += mean_intensity * visible_count
                if cell_changed:
                    changed_pixels += cell_changed
                    regions.append(RegionChange(
                        row, column, x0, y0, x1, y1,
                        cell_changed / visible_count, mean_intensity,
                        cell_changed, visible_count,
                    ))

        return FrameSummary(
            width, height, True, rows, columns,
            changed_pixels / visible_pixels,
            intensity_total / visible_pixels,
            tuple(regions), visible_pixels, changed_pixels, mask_area, threshold,
        )
    finally:
        for image in (before, after, difference, max_channel_difference, visible_mask):
            if image is not None:
                image.close()


# Signature: OpenAI-Codex_beta_reading
# Signature: OpenAI-Codex_beta_vision_bounds
# Signature: OpenAI-Codex


# Numeric history keeps only keyed field identifiers and bounded numeric facts.
from collections import Counter
from dataclasses import field
import hashlib
import hmac
import secrets


@dataclass(frozen=True, slots=True)
class NumericReadingDifference:
    index: int
    field_name: str | None
    unit: str | None
    previous: Decimal | None
    current: Decimal | None
    difference: Decimal | None
    status: str


@dataclass(frozen=True, slots=True)
class NumericReadingHistory:
    previous_frame: int | None
    current_frame: int
    previous_ms: int | None
    current_ms: int
    rows: tuple[NumericReadingDifference, ...]


@dataclass(frozen=True, slots=True)
class _NumericReadingPoint:
    key: bytes = field(repr=False)
    box: PixelBox
    unit: str | None
    value: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class _NumericReadingCandidate:
    # OpenAI-Codex_SourceCode05
    owner: object = field(repr=False)
    revision: int
    digest_key: bytes = field(repr=False)
    scope_digest: bytes = field(repr=False)
    points: tuple[_NumericReadingPoint, ...] = field(repr=False)
    history: NumericReadingHistory = field(repr=False)


def _history_unit(value):
    if value in ("HP", "FPS"):
        value = value.lower()
    if value != "%" and not (value.isascii() and value.isalpha() and value.islower()):
        return None
    return _numeric_unit(value)


def _history_number(value):
    if type(value) is int:
        if value.bit_length() > 40:
            return None
        value = str(value)
    elif type(value) is float:
        if not math.isfinite(value):
            return None
        value = repr(value)
    elif type(value) is not str:
        return None
    if len(value) > 64:
        return None
    value = value.strip().replace("−", "-")
    match = re.fullmatch(r"([+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?)(?:\s*([A-Za-z]+|%))?", value)
    if not match:
        return None
    suffix = match.group(2)
    unit = _history_unit(suffix) if suffix else None
    if suffix and unit is None:
        return None
    number = Decimal(match.group(1))
    return (Decimal(0) if number == 0 else number), unit


def _history_field(row):
    text = getattr(row, "text", None)
    if type(text) is not str or len(text) > 80:
        return None
    if any(c.isnumeric() and c not in "0123456789" for c in text):
        return None
    text = unicodedata.normalize("NFC", text).strip()
    parts = re.split(r"\s*[:=]\s*", text)
    if len(parts) > 2:
        return None
    name = parts[0].strip()
    unit = None
    suffix = re.fullmatch(r"(.+?)\s*\(([A-Za-z]+|%)\)", name)
    if suffix:
        name, raw_unit = suffix.groups()
        unit = _history_unit(raw_unit)
        if unit is None:
            return None
    name = " ".join(name.split())
    if not 1 <= len(name) <= 32 or any(
            not (c.isalpha() or unicodedata.category(c).startswith("M") or c == " ")
            for c in name):
        return None
    parsed = []
    if len(parts) == 2:
        parsed.append(_history_number(parts[1]))
    value = getattr(row, "value", None)
    if value is not None:
        parsed.append(_history_number(value))
    if not parsed or any(item is None for item in parsed):
        return name, None
    numbers = {number for number, _ in parsed}
    units = {value_unit for _, value_unit in parsed if value_unit is not None}
    if unit is not None:
        units.add(unit)
    if len(numbers) != 1 or len(units) > 1:
        return name, None
    return name, (parsed[0][0], next(iter(units), None))


class StaleNumericReading(ValueError):
    """A late reading cannot replace the newest confirmed baseline."""


class NumericReadingSession:
    """Compare two explicitly approved readings without retaining recognized text."""

    def __init__(self):
        self._owner = object()
        self._revision = 0
        self.clear()

    def clear(self):
        self._revision += 1
        self._key = None
        self._scope = None
        self._points = ()
        self._frame = self._time = None

    @staticmethod
    def _digest(key, domain, value):
        return hmac.digest(key, domain + value.encode("utf-8"), hashlib.sha256)

    def preview(self, text_rows, verification, *, scope, frame_id, captured_at_ms, is_current):
        """Build a bounded comparison candidate without changing the confirmed baseline."""
        revision = self._revision
        try:
            if (is_current() is not True or not isinstance(verification, ScopeReadingVerification)
                    or type(frame_id) is not int or frame_id < 0
                    or type(captured_at_ms) is not int or captured_at_ms < 0
                    or type(scope) is not tuple or len(repr(scope)) > 8192
                    or not isinstance(text_rows, (tuple, list)) or len(text_rows) > 32):
                raise ValueError("The reading is no longer available")
            digest_key = self._key if self._key is not None else secrets.token_bytes(32)
            scope_digest = self._digest(digest_key, b"scope\0", repr(scope))
            same_scope = self._scope == scope_digest
            if same_scope and self._frame is not None and (
                    frame_id <= self._frame or captured_at_ms <= self._time):
                if is_current() is not True:
                    raise ValueError("The reading is no longer available")
                raise StaleNumericReading("A newer reading is already available")
            newer = (self._frame is not None and frame_id > self._frame
                     and captured_at_ms > self._time
                     and captured_at_ms - self._time <= 30_000)
            comparable = same_scope and newer
            old_points = self._points if comparable else ()
            old_frame = self._frame if comparable else None
            old_time = self._time if comparable else None
            candidates = []
            observations = [o for o in verification.observations if o.kind == "text"]
            if len(observations) != len(text_rows) or len(observations) > 32:
                raise ValueError("The reading is no longer available")
            for i, (row, obs) in enumerate(zip(text_rows, observations)):
                if obs.index != i:
                    raise ValueError("The reading is no longer available")
                parsed = _history_field(row)
                key = self._digest(digest_key, b"field\0", _normalized_field(parsed[0])) if parsed else None
                value = parsed[1] if parsed else None
                valid = (obs.adoptable is True and not obs.reasons and not verification.conflicts
                         and obs.confidence >= SCOPE_EVIDENCE_THRESHOLD and value is not None)
                candidates.append((i, parsed[0] if parsed else None, key, value, obs.source_box, valid))
            counts = Counter(item[2] for item in candidates if item[2] is not None)
            points = tuple(_NumericReadingPoint(key, box, value[1], value[0])
                           for _, _, key, value, box, valid in candidates
                           if valid and counts[key] == 1)
            results = []
            for i, name, key, value, box, valid in candidates:
                if not valid or counts[key] != 1:
                    results.append(NumericReadingDifference(i, None, None, None, None, None, "unconfirmed"))
                    continue
                matches = [p for p in old_points if p.key == key]
                match = matches[0] if len(matches) == 1 else None
                if match is None or match.unit != value[1] or not _near_same_region(match.box, box):
                    results.append(NumericReadingDifference(
                        i, name, value[1], None, value[0], None,
                        "needs earlier matching reading" if comparable else "needs a later frame"))
                else:
                    results.append(NumericReadingDifference(
                        i, name, value[1], match.value, value[0], value[0] - match.value, "compared"))
            if is_current() is not True or self._revision != revision:
                raise ValueError("The reading is no longer available")
            history = NumericReadingHistory(old_frame, frame_id, old_time, captured_at_ms, tuple(results))
            return _NumericReadingCandidate(self._owner, revision, digest_key, scope_digest, points, history)
        except StaleNumericReading:
            raise
        except Exception:
            raise ValueError("The reading is no longer available") from None

    def commit(self, candidate, *, is_current):
        """Commit one candidate after its caller explicitly confirms the visible readings."""
        if (type(candidate) is not _NumericReadingCandidate or candidate.owner is not self._owner
                or candidate.revision != self._revision):
            raise StaleNumericReading("The reading candidate is no longer current")
        if is_current() is not True or candidate.revision != self._revision:
            raise ValueError("The reading is no longer available")
        self._revision += 1
        self._key, self._scope, self._points = candidate.digest_key, candidate.scope_digest, candidate.points
        self._frame, self._time = candidate.history.current_frame, candidate.history.current_ms
        return candidate.history

    def review(self, text_rows, verification, *, scope, frame_id, captured_at_ms, is_current):
        """Apply a reading that the caller has already explicitly approved."""
        try:
            candidate = self.preview(
                text_rows, verification, scope=scope, frame_id=frame_id,
                captured_at_ms=captured_at_ms, is_current=is_current,
            )
            return self.commit(candidate, is_current=is_current)
        except StaleNumericReading:
            raise
        except Exception:
            self.clear()
            raise ValueError("The reading is no longer available") from None


def format_numeric_reading_history(history):
    """Format only validated current field names and numeric facts for local review."""
    lines = ["Local numeric comparison · confirmed readings only"]
    if history.previous_frame is None:
        lines.append("A later confirmed frame is needed for comparison.")
    else:
        lines.append(f"Frames {history.previous_frame} → {history.current_frame} · "
                     f"capture time {history.previous_ms} → {history.current_ms} ms")
    for row in history.rows:
        if row.status == "compared":
            unit = f" {row.unit}" if row.unit else ""
            lines.append(f"{row.field_name} · {row.previous:f} → {row.current:f}{unit} "
                         f"· difference {row.difference:+f}{unit}")
        else:
            lines.append(f"Text observation {row.index + 1} · {row.status}.")
    if not history.rows:
        lines.append("No text observations were available.")
    lines.append("Values are model-reported and may be incorrect. No action was taken.")
    return "\n".join(lines)
