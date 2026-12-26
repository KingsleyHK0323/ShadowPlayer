"""Human-confirmed visual features and bounded offline teaching. OpenAI-Codex_beta_scope_qa."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import math
import re
import statistics
import unicodedata
from fractions import Fraction
from typing import Literal


FEATURE_SCHEMA = "shadowplayer-visual-feature/2"
EXAMPLE_SCHEMA = "shadowplayer-visual-example/2"
DATASET_SCHEMA = "shadowplayer-visual-dataset/2"
MODEL_SCHEMA = "shadowplayer-visual-teaching/2"
MODEL_ALGORITHM = "visual-knn-v2"

MIN_REGION_DIMENSION = 16
MAX_REGION_DIMENSION = 1024
MAX_REGION_PIXELS = 262_144
MIN_MEAN_LUMINANCE = 0.02
MAX_MEAN_LUMINANCE = 0.98
MIN_CONTRAST = 0.02
MAX_ASPECT_RATIO = 16.0

FEATURE_LUMA_WIDTH = 24
FEATURE_LUMA_HEIGHT = 16
FEATURE_CHROMA_WIDTH = 6
FEATURE_CHROMA_HEIGHT = 4
LUMA_VALUE_COUNT = FEATURE_LUMA_WIDTH * FEATURE_LUMA_HEIGHT
CHROMA_VALUE_COUNT = FEATURE_CHROMA_WIDTH * FEATURE_CHROMA_HEIGHT * 2

MAX_EXAMPLES = 512
MIN_EXAMPLES = 4
MIN_EXAMPLES_PER_LABEL = 2
MAX_SERIALIZED_BYTES = 1280 * 1024
MAX_RELATIVE_TIME_MS = 24 * 60 * 60 * 1000
MAX_IDENTIFIER = 2_147_483_647
REGION_ANCHOR_TOLERANCE = 0.02
SUPPORT_RADIUS = 0.16
MIN_PREDICTION_SUPPORT = 2
MIN_PREDICTION_MARGIN = 0.03
MAX_BEST_TO_SECOND_RATIO = 2.0 / 3.0
INPUT_SOURCES = frozenset({"keyboard", "mouse", "controller", "no_action"})
ACTION_SOURCES = ("keyboard", "mouse", "controller")
_LEGACY_ACTION_SOURCE = object()
_LABEL_PUNCTUATION = frozenset(" -_.()")
_DATASET_KEYS = {
    "schema", "feature_schema", "example_schema", "normalized_region_anchor", "examples",
}
_MODEL_KEYS = {
    "schema", "algorithm", "feature_schema", "example_schema",
    "normalized_region_anchor", "examples",
}
_FEATURE_KEYS = {
    "schema", "luma_grid", "chroma_grid", "aspect_ratio_milli",
    "mean_luminance_q255", "contrast_q255", "pillow_version",
}
_EXAMPLE_KEYS = {
    "schema", "example_id", "feature", "label_id", "confirmed_label",
    "relative_time_ms", "segment_id", "action", "normalized_region", "input_source",
}


def _integer(value, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} through {high}")
    return value


def _number(value, name: str, low: float, high: float) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError(f"{name} must be a finite number from {low} through {high}")
    return result


def _region(value) -> tuple[float, float, float, float]:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError("normalized_region must contain left, top, right, bottom")
    left, top, right, bottom = (
        _number(item, "normalized_region coordinate", 0.0, 1.0) for item in value
    )
    if left >= right or top >= bottom:
        raise ValueError("normalized_region must have positive width and height")
    return left, top, right, bottom


def visual_regions_match(
    first,
    second,
    *,
    tolerance: float = REGION_ANCHOR_TOLERANCE,
) -> bool:
    """Return whether two normalized regions plausibly refer to the same target."""
    first_region = _region(first)
    second_region = _region(second)
    tolerance = _number(tolerance, "tolerance", 0.0, REGION_ANCHOR_TOLERANCE)
    if first_region == second_region:
        return True

    left_a, top_a, right_a, bottom_a = (
        Fraction(str(value)) for value in first_region
    )
    left_b, top_b, right_b, bottom_b = (
        Fraction(str(value)) for value in second_region
    )
    tolerance_fraction = Fraction(str(tolerance))
    left_difference = abs(left_a - left_b)
    top_difference = abs(top_a - top_b)
    right_difference = abs(right_a - right_b)
    bottom_difference = abs(bottom_a - bottom_b)
    if any(difference > tolerance_fraction for difference in (
        left_difference, top_difference, right_difference, bottom_difference,
    )):
        return False

    smaller_width = min(right_a - left_a, right_b - left_b)
    smaller_height = min(bottom_a - top_a, bottom_b - top_b)
    return (
        left_difference <= 0.25 * smaller_width
        and right_difference <= 0.25 * smaller_width
        and top_difference <= 0.25 * smaller_height
        and bottom_difference <= 0.25 * smaller_height
    )


def _short_label(value) -> str:
    if not isinstance(value, str) or not value or len(value) > 32:
        raise ValueError("confirmed_label must contain 1 through 32 characters")
    if value != value.strip() or unicodedata.normalize("NFC", value) != value:
        raise ValueError("confirmed_label must be trimmed NFC text")
    if len(value.encode("utf-8")) > 96:
        raise ValueError("confirmed_label exceeds 96 UTF-8 bytes")
    for character in value:
        category = unicodedata.category(character)
        if not (category[0] in "LMN" or character in _LABEL_PUNCTUATION):
            raise ValueError("confirmed_label contains unsupported characters")
    if not any(unicodedata.category(character)[0] in "LN" for character in value):
        raise ValueError("confirmed_label must contain a letter or number")
    return value


def _pillow_version(value) -> str | None:
    if value is None:
        return None
    if (not isinstance(value, str) or len(value) > 64
            or not re.fullmatch(r"[0-9][0-9A-Za-z+-]*(?:\.[0-9A-Za-z+-]+){1,5}", value)):
        raise ValueError("pillow_version must be a bounded ASCII version string or None")
    return value


@dataclass(frozen=True, slots=True)
class VisualFeature:
    """A fixed-size numeric descriptor; it never contains source pixels."""

    luma_grid: tuple[int, ...]
    chroma_grid: tuple[int, ...]
    aspect_ratio_milli: int
    mean_luminance_q255: int
    contrast_q255: int
    pillow_version: str | None = None

    def __post_init__(self):
        if not isinstance(self.luma_grid, tuple) or len(self.luma_grid) != LUMA_VALUE_COUNT:
            raise ValueError(f"luma_grid must contain {LUMA_VALUE_COUNT} integer values")
        if not isinstance(self.chroma_grid, tuple) or len(self.chroma_grid) != CHROMA_VALUE_COUNT:
            raise ValueError(f"chroma_grid must contain {CHROMA_VALUE_COUNT} integer values")
        for value in self.luma_grid:
            _integer(value, "luma_grid value", 0, 255)
        for value in self.chroma_grid:
            _integer(value, "chroma_grid value", 0, 255)
        for index in range(0, CHROMA_VALUE_COUNT, 2):
            if self.chroma_grid[index] + self.chroma_grid[index + 1] > 255:
                raise ValueError("chroma_grid red and green values may not exceed their normalized range")
        _integer(self.aspect_ratio_milli, "aspect_ratio_milli", 62, 16_000)
        _integer(self.mean_luminance_q255, "mean_luminance_q255", 5, 250)
        _integer(self.contrast_q255, "contrast_q255", 5, 255)
        _pillow_version(self.pillow_version)

    def to_dict(self) -> dict:
        return {
            "schema": FEATURE_SCHEMA,
            "luma_grid": list(self.luma_grid),
            "chroma_grid": list(self.chroma_grid),
            "aspect_ratio_milli": self.aspect_ratio_milli,
            "mean_luminance_q255": self.mean_luminance_q255,
            "contrast_q255": self.contrast_q255,
            "pillow_version": self.pillow_version,
        }

    @classmethod
    def from_dict(cls, value) -> VisualFeature:
        if not isinstance(value, dict) or set(value) != _FEATURE_KEYS:
            raise ValueError("Invalid visual feature fields")
        if value.get("schema") != FEATURE_SCHEMA:
            raise ValueError("Unsupported visual feature schema")
        luma = value["luma_grid"]
        chroma = value["chroma_grid"]
        if not isinstance(luma, list) or not isinstance(chroma, list):
            raise ValueError("Visual feature grids must be arrays")
        return cls(
            tuple(luma), tuple(chroma), value["aspect_ratio_milli"],
            value["mean_luminance_q255"], value["contrast_q255"],
            value["pillow_version"],
        )


def _letterbox(image, target_width: int, target_height: int, fill):
    Image = _pillow_image_module()
    width, height = image.size
    factor = min(target_width / width, target_height / height)
    width_out = max(1, min(target_width, int(round(width * factor))))
    height_out = max(1, min(target_height, int(round(height * factor))))
    resized = image.resize((width_out, height_out), Image.Resampling.LANCZOS)
    canvas = Image.new(image.mode, (target_width, target_height), fill)
    canvas.paste(resized, ((target_width - width_out) // 2,
                           (target_height - height_out) // 2))
    resized.close()
    return canvas


def _pillow_image_module():
    try:
        from PIL import Image
    except ImportError as error:
        raise RuntimeError("Pillow is required for visual teaching features") from error
    return Image


# OpenAI-Codex_SourceCode01
def _flattened_pixels(image):
    """Read pixels in row order with the native sequence for each Pillow version."""
    get_flattened_data = getattr(image, "get_flattened_data", None)
    if get_flattened_data is not None:
        return get_flattened_data()
    return image.getdata()  # Older Pillow versions do not deprecate this API.


def extract_masked_region_feature(
    image,
    *,
    mask_applied: Literal[True],
    max_dimension: int = MAX_REGION_DIMENSION,
    max_pixels: int = MAX_REGION_PIXELS,
) -> VisualFeature:
    """Extract numeric features from one pre-cropped, mask-disjoint local region.

    ``mask_applied`` is a caller attestation, not proof. This helper has no access to
    the source image, crop coordinates, mask list, filesystem, or network.
    """
    if mask_applied is not True:
        raise PermissionError("Only an explicitly masked region can be taught")
    max_dimension = _integer(max_dimension, "max_dimension", 1, MAX_REGION_DIMENSION)
    max_pixels = _integer(max_pixels, "max_pixels", 1, MAX_REGION_PIXELS)
    Image = _pillow_image_module()
    import PIL
    pillow_version = _pillow_version(PIL.__version__)
    if not isinstance(image, Image.Image):
        raise ValueError("A local image region is required")
    width, height = image.size
    if (type(width) is not int or type(height) is not int
            or width < MIN_REGION_DIMENSION or height < MIN_REGION_DIMENSION):
        raise ValueError("The selected region is smaller than the minimum dimensions")
    if width > max_dimension or height > max_dimension:
        raise ValueError("The selected region exceeds max_dimension")
    if width * height > max_pixels:
        raise ValueError("The selected region exceeds max_pixels")
    aspect = width / height
    if not (1 / MAX_ASPECT_RATIO <= aspect <= MAX_ASPECT_RATIO):
        raise ValueError("The selected region aspect ratio is outside the supported range")

    rgba = image.convert("RGBA")
    black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
    visible = Image.alpha_composite(black, rgba).convert("RGB")
    rgba.close()
    black.close()
    try:
        rgb_pixels = _flattened_pixels(visible)
        luminance = [
            (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
            for red, green, blue in rgb_pixels
        ]
        mean_luminance = sum(luminance) / len(luminance)
        variance = sum((value - mean_luminance) ** 2 for value in luminance) / len(luminance)
        contrast = math.sqrt(variance)
        if not MIN_MEAN_LUMINANCE <= mean_luminance <= MAX_MEAN_LUMINANCE:
            raise ValueError("The selected region brightness is outside the supported range")
        if contrast < MIN_CONTRAST:
            raise ValueError("The selected region contains too little visual information")

        luma_bytes = bytes(round(value * 255) for value in luminance)
        luma_image = Image.frombytes("L", (width, height), luma_bytes)
        mean_rgb = tuple(round(sum(pixel[channel] for pixel in rgb_pixels) / len(rgb_pixels))
                         for channel in range(3))
        try:
            luma_canvas = _letterbox(
                luma_image, FEATURE_LUMA_WIDTH, FEATURE_LUMA_HEIGHT,
                round(mean_luminance * 255),
            )
            color_canvas = _letterbox(
                visible, FEATURE_CHROMA_WIDTH, FEATURE_CHROMA_HEIGHT, mean_rgb,
            )
        finally:
            luma_image.close()

        try:
            normalizer = max(contrast, MIN_CONTRAST)
            luma_grid = tuple(
                max(0, min(255, round(128 + max(-3.0, min(3.0,
                    (value / 255.0 - mean_luminance) / normalizer)) * (127 / 3))))
                for value in _flattened_pixels(luma_canvas)
            )
            chroma_values = []
            for red, green, blue in _flattened_pixels(color_canvas):
                total = red + green + blue
                if total == 0:
                    red_chroma = green_chroma = 85
                else:
                    red_chroma = round(red * 255 / total)
                    green_chroma = round(green * 255 / total)
                    if red_chroma + green_chroma > 255:
                        green_chroma = 255 - red_chroma
                chroma_values.extend((red_chroma, green_chroma))
        finally:
            luma_canvas.close()
            color_canvas.close()
        return VisualFeature(
            luma_grid=luma_grid,
            chroma_grid=tuple(chroma_values),
            aspect_ratio_milli=round(aspect * 1000),
            mean_luminance_q255=round(mean_luminance * 255),
            contrast_q255=round(min(1.0, contrast) * 255),
            pillow_version=pillow_version,
        )
    finally:
        visible.close()


@dataclass(frozen=True, slots=True)
class VisualExample:
    """One human-confirmed label and optional, explicitly sourced action."""

    example_id: int
    feature: VisualFeature
    label_id: int
    confirmed_label: str
    relative_time_ms: int
    segment_id: int
    action: float | None
    normalized_region: tuple[float, float, float, float]
    input_source: str

    def __post_init__(self):
        _integer(self.example_id, "example_id", 1, MAX_IDENTIFIER)
        if not isinstance(self.feature, VisualFeature):
            raise ValueError("feature must be a validated VisualFeature")
        _integer(self.label_id, "label_id", 1, MAX_IDENTIFIER)
        _short_label(self.confirmed_label)
        _integer(self.relative_time_ms, "relative_time_ms", 0, MAX_RELATIVE_TIME_MS)
        _integer(self.segment_id, "segment_id", 1, MAX_IDENTIFIER)
        if self.action is not None:
            action = _number(self.action, "action", -1.0, 1.0)
            object.__setattr__(self, "action", action)
        if not isinstance(self.input_source, str) or self.input_source not in INPUT_SOURCES:
            raise ValueError("input_source must be keyboard, mouse, controller, or no_action")
        if self.input_source == "no_action" and self.action is not None:
            raise ValueError("no_action source requires action=None")
        object.__setattr__(self, "normalized_region", _region(self.normalized_region))

    def to_dict(self) -> dict:
        return {
            "schema": EXAMPLE_SCHEMA,
            "example_id": self.example_id,
            "feature": self.feature.to_dict(),
            "label_id": self.label_id,
            "confirmed_label": self.confirmed_label,
            "relative_time_ms": self.relative_time_ms,
            "segment_id": self.segment_id,
            "action": self.action,
            "normalized_region": list(self.normalized_region),
            "input_source": self.input_source,
        }

    @classmethod
    def from_dict(cls, value) -> VisualExample:
        if not isinstance(value, dict) or set(value) != _EXAMPLE_KEYS:
            raise ValueError("Invalid visual example fields")
        if value.get("schema") != EXAMPLE_SCHEMA:
            raise ValueError("Unsupported visual example schema")
        return cls(
            example_id=value["example_id"],
            feature=VisualFeature.from_dict(value["feature"]),
            label_id=value["label_id"],
            confirmed_label=value["confirmed_label"],
            relative_time_ms=value["relative_time_ms"],
            segment_id=value["segment_id"],
            action=value["action"],
            normalized_region=value["normalized_region"],
            input_source=value["input_source"],
        )


@dataclass(frozen=True, slots=True)
class VisualPrediction:
    """A bounded result; unknown and conflict predictions never contain actions.

    ``support_count`` counts all same-label examples within ``SUPPORT_RADIUS``
    for the nearest label, before the shape check. ``distance`` is that label's
    mean distance to its two nearest examples; ``margin`` is the second-best
    label score minus this score. ``action_support_count`` counts in-radius,
    shape-consistent examples with an explicit non-None action, after the label
    clears the score, radius, margin, and ratio gates.
    """

    status: Literal["supported", "unknown", "conflict"]
    label_id: int | None
    confirmed_label: str | None
    action: float | None
    support_count: int
    distance: float | None
    margin: float | None
    normalized_region_anchor: tuple[float, float, float, float]
    action_support_count: int
    action_source: str | None = None
    action_reason: str | None = None
    combined_action: float | None = None


def _validated_examples(examples, *, require_fit: bool):
    if not isinstance(examples, (tuple, list)):
        raise ValueError("examples must be a bounded list or tuple")
    if len(examples) > MAX_EXAMPLES:
        raise ValueError(f"No more than {MAX_EXAMPLES} visual examples are allowed")
    validated = tuple(
        row if isinstance(row, VisualExample) else VisualExample.from_dict(row)
        for row in examples
    )
    ids = set()
    label_text_by_id = {}
    label_id_by_text = {}
    label_rows = {}
    seen_segments = set()
    current_segment = None
    previous_time = None
    anchor = None
    for example in validated:
        if example.example_id in ids:
            raise ValueError("Visual example IDs must be unique")
        ids.add(example.example_id)
        old_text = label_text_by_id.setdefault(example.label_id, example.confirmed_label)
        old_id = label_id_by_text.setdefault(example.confirmed_label, example.label_id)
        if old_text != example.confirmed_label or old_id != example.label_id:
            raise ValueError("Each confirmed label and label_id must map one-to-one")
        label_rows.setdefault(example.label_id, []).append(example)
        if anchor is None:
            anchor = example.normalized_region
        elif not visual_regions_match(anchor, example.normalized_region):
            raise ValueError("All examples must use the same normalized region anchor")

        if example.segment_id != current_segment:
            if example.segment_id in seen_segments:
                raise ValueError("Examples from a segment must form one contiguous block")
            if current_segment is not None and example.segment_id <= current_segment:
                raise ValueError("Segments must be ordered by ascending segment_id")
            if example.relative_time_ms != 0:
                raise ValueError("Each segment must start at relative_time_ms=0")
            seen_segments.add(example.segment_id)
            current_segment = example.segment_id
            previous_time = 0
        else:
            if example.relative_time_ms <= previous_time:
                raise ValueError("relative_time_ms must strictly increase within each segment")
            previous_time = example.relative_time_ms

    if require_fit:
        if len(validated) < MIN_EXAMPLES:
            raise ValueError("At least four confirmed examples are required to fit")
        if len(label_rows) < 2:
            raise ValueError("At least two distinct confirmed labels are required to fit")
        for label_id, rows in label_rows.items():
            if len(rows) < MIN_EXAMPLES_PER_LABEL:
                raise ValueError(f"Label {label_id} needs at least two examples")
    return validated, anchor, label_rows


def _ensure_json_size(document) -> None:
    try:
        utf8_encoded = json.dumps(
            document, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        ascii_encoded = json.dumps(
            document, ensure_ascii=True, separators=(",", ":"), allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise ValueError("The visual teaching document is not canonical JSON") from error
    if max(len(utf8_encoded), len(ascii_encoded)) > MAX_SERIALIZED_BYTES:
        raise ValueError(f"Visual teaching data exceeds {MAX_SERIALIZED_BYTES} bytes")


def visual_examples_to_dict(examples) -> dict:
    """Validate and serialize 0..512 rows without requiring a trainable dataset."""
    validated, anchor, _ = _validated_examples(examples, require_fit=False)
    document = {
        "schema": DATASET_SCHEMA,
        "feature_schema": FEATURE_SCHEMA,
        "example_schema": EXAMPLE_SCHEMA,
        "normalized_region_anchor": list(anchor) if anchor is not None else None,
        "examples": [example.to_dict() for example in validated],
    }
    _ensure_json_size(document)
    return document


def visual_examples_from_dict(value) -> tuple[VisualExample, ...]:
    """Load individually validated examples without fitting or enforcing fit counts."""
    if not isinstance(value, dict) or set(value) != _DATASET_KEYS:
        raise ValueError("Invalid visual dataset fields")
    if (value.get("schema") != DATASET_SCHEMA
            or value.get("feature_schema") != FEATURE_SCHEMA
            or value.get("example_schema") != EXAMPLE_SCHEMA):
        raise ValueError("Unsupported visual dataset schema")
    _ensure_json_size(value)
    rows = value["examples"]
    if not isinstance(rows, list):
        raise ValueError("Visual dataset examples must be an array")
    validated, anchor, _ = _validated_examples(rows, require_fit=False)
    declared_anchor = value["normalized_region_anchor"]
    if anchor is None:
        if declared_anchor is not None:
            raise ValueError("An empty visual dataset cannot declare a region anchor")
    elif _region(declared_anchor) != anchor:
        raise ValueError("Visual dataset region anchor does not match its examples")
    return validated


def _feature_distance(first: VisualFeature, second: VisualFeature) -> float:
    first_luma_mean = sum(first.luma_grid) / LUMA_VALUE_COUNT
    second_luma_mean = sum(second.luma_grid) / LUMA_VALUE_COUNT
    first_luma = [value - first_luma_mean for value in first.luma_grid]
    second_luma = [value - second_luma_mean for value in second.luma_grid]
    luma_denominator = math.sqrt(2 * (
        sum(value * value for value in first_luma)
        + sum(value * value for value in second_luma)
    ))
    if luma_denominator == 0:
        luma = 0.0
    else:
        luma = math.sqrt(sum(
            (left - right) ** 2
            for left, right in zip(first_luma, second_luma, strict=True)
        )) / luma_denominator

    channel_rms = []
    first_red = first.chroma_grid[0::2]
    second_red = second.chroma_grid[0::2]
    for first_channel, second_channel in (
        (first_red, second_red),
        (first.chroma_grid[1::2], second.chroma_grid[1::2]),
    ):
        first_mean = sum(first_channel) / len(first_channel)
        second_mean = sum(second_channel) / len(second_channel)
        channel_rms.append(math.sqrt(sum(
            ((left - first_mean) - (right - second_mean)) ** 2
            for left, right in zip(first_channel, second_channel, strict=True)
        ) / len(first_channel)))
    chroma_shape = sum(channel_rms)
    mean_red_chroma = abs(
        sum(first_red) / len(first_red) - sum(second_red) / len(second_red)
    )
    first_aspect = first.aspect_ratio_milli / 1000
    second_aspect = second.aspect_ratio_milli / 1000
    aspect = abs(math.log(first_aspect / second_aspect))
    distance = (
        0.74 * luma
        + 0.18 * min(1.0, chroma_shape / 48)
        + 0.08 * min(1.0, mean_red_chroma / 65)
        + 0.08 * aspect
    )
    return min(1.0, distance)


def _shape_consistent(first: VisualFeature, second: VisualFeature) -> bool:
    """Check whether two luminance shapes agree, allowing only a small translation."""
    first_mean = sum(first.luma_grid) / LUMA_VALUE_COUNT
    second_mean = sum(second.luma_grid) / LUMA_VALUE_COUNT
    x = [value - first_mean for value in first.luma_grid]
    y = [value - second_mean for value in second.luma_grid]
    difference = [left - right for left, right in zip(x, y, strict=True)]
    midpoint = [(left + right) / 2 for left, right in zip(x, y, strict=True)]
    x_energy = sum(value * value for value in x)
    y_energy = sum(value * value for value in y)
    difference_energy = sum(value * value for value in difference)
    denominator = 2 * (x_energy + y_energy)

    if not all(math.isfinite(value) for value in
               (x_energy, y_energy, difference_energy, denominator)):
        return False
    if difference_energy == 0:
        return True
    if denominator <= 0:
        return False

    raw_difference = math.sqrt(difference_energy / denominator)
    if not math.isfinite(raw_difference):
        return False
    if raw_difference <= 0.08:
        return True

    horizontal = [0.0] * LUMA_VALUE_COUNT
    vertical = [0.0] * LUMA_VALUE_COUNT
    for row in range(FEATURE_LUMA_HEIGHT):
        row_start = row * FEATURE_LUMA_WIDTH
        for column in range(1, FEATURE_LUMA_WIDTH - 1):
            index = row_start + column
            horizontal[index] = (midpoint[index + 1] - midpoint[index - 1]) / 2
    for row in range(1, FEATURE_LUMA_HEIGHT - 1):
        row_start = row * FEATURE_LUMA_WIDTH
        for column in range(FEATURE_LUMA_WIDTH):
            index = row_start + column
            vertical[index] = (
                midpoint[index + FEATURE_LUMA_WIDTH]
                - midpoint[index - FEATURE_LUMA_WIDTH]
            ) / 2

    uu = sum(value * value for value in horizontal)
    uv = sum(left * right for left, right in zip(horizontal, vertical, strict=True))
    vv = sum(value * value for value in vertical)
    ud = sum(left * right for left, right in zip(horizontal, difference, strict=True))
    vd = sum(left * right for left, right in zip(vertical, difference, strict=True))
    determinant = uu * vv - uv * uv
    if not all(math.isfinite(value) for value in (uu, uv, vv, ud, vd, determinant)):
        return False

    if determinant <= 1e-5:
        shift_x = shift_y = 0.0
    else:
        shift_x = (ud * vv - vd * uv) / determinant
        shift_y = (vd * uu - ud * uv) / determinant
        if not math.isfinite(shift_x) or not math.isfinite(shift_y):
            return False
        shift_x = max(-0.5, min(0.5, shift_x))
        shift_y = max(-0.5, min(0.5, shift_y))

    residual = sum(
        (delta - shift_x * grad_x - shift_y * grad_y) ** 2
        for delta, grad_x, grad_y in zip(difference, horizontal, vertical, strict=True)
    )
    if not math.isfinite(residual):
        return False
    relative_residual = math.sqrt(max(0.0, residual) / denominator)
    explained_fraction = 1.0 - residual / difference_energy
    shift_magnitude = math.sqrt(shift_x * shift_x + shift_y * shift_y)
    if not all(math.isfinite(value) for value in
               (relative_residual, explained_fraction, shift_magnitude)):
        return False
    return (relative_residual <= 0.08
            or (explained_fraction >= 1.0 / 3.0 and shift_magnitude < 0.5))


def _action_direction(value: float) -> int:
    return 0 if value == 0 else 1 if value > 0 else -1


def _median_for_consistent_action_direction(actions) -> tuple[float | None, str | None]:
    if len(actions) < MIN_PREDICTION_SUPPORT:
        return None, None
    if len({_action_direction(action) for action in actions}) != 1:
        return None, "conflicting_action_directions"
    return float(statistics.median(actions)), None


class VisualTeachingModel:
    """A human-supervised nearest-neighbor visual classifier with explicit abstention."""

    def __init__(self, examples):
        validated, anchor, label_rows = _validated_examples(examples, require_fit=True)
        self._examples = validated
        self._normalized_region_anchor = anchor
        self._label_rows = {label_id: tuple(rows) for label_id, rows in label_rows.items()}
        self._label_text = {label_id: rows[0].confirmed_label
                            for label_id, rows in self._label_rows.items()}
        self._last_timestamp_ms = None

    @classmethod
    def fit(cls, examples) -> VisualTeachingModel:
        return cls(examples)

    @property
    def examples(self) -> tuple[VisualExample, ...]:
        return self._examples

    @property
    def normalized_region_anchor(self) -> tuple[float, float, float, float]:
        return self._normalized_region_anchor

    def reset(self) -> None:
        """Clear only the non-persistent observation clock."""
        self._last_timestamp_ms = None

    def remove_example(self, example_id: int) -> None:
        """Atomically remove a row only if the remaining examples still fit."""
        _integer(example_id, "example_id", 1, MAX_IDENTIFIER)
        if not any(example.example_id == example_id for example in self._examples):
            raise KeyError(example_id)
        removed = next(example for example in self._examples if example.example_id == example_id)
        remaining = [example for example in self._examples if example.example_id != example_id]
        segment_rows = [example for example in remaining
                        if example.segment_id == removed.segment_id]
        if segment_rows and segment_rows[0].relative_time_ms != 0:
            offset = segment_rows[0].relative_time_ms
            remaining = [
                replace(example, relative_time_ms=example.relative_time_ms - offset)
                if example.segment_id == removed.segment_id else example
                for example in remaining
            ]
        candidate = type(self).fit(remaining)
        self._examples = candidate._examples
        self._normalized_region_anchor = candidate._normalized_region_anchor
        self._label_rows = candidate._label_rows
        self._label_text = candidate._label_text
        self.reset()

    def observe(self, timestamp_ms: int, feature: VisualFeature, *,
                action_source=_LEGACY_ACTION_SOURCE, include_combined_action=False) -> VisualPrediction:
        """Classify one feature; invalid clocks raise without advancing state.

        A supported label needs two in-radius, shape-consistent examples, the
        minimum margin, and a best-to-second score ratio no greater than two
        thirds. A returned action separately needs two shape-consistent,
        in-radius examples with explicit actions that agree on direction. Pass
        an action source to require both examples from that source. An omitted
        source preserves the legacy combined action result when its directions
        agree. Explicit None requests no action.
        """
        if type(include_combined_action) is not bool:
            raise ValueError("include_combined_action must be a boolean")
        _integer(timestamp_ms, "timestamp_ms", 0, MAX_RELATIVE_TIME_MS)
        if self._last_timestamp_ms is None:
            if timestamp_ms != 0:
                raise ValueError("The first observation after reset must start at timestamp_ms=0")
        elif timestamp_ms <= self._last_timestamp_ms:
            raise ValueError("Observation timestamps must strictly increase")
        if not isinstance(feature, VisualFeature):
            raise ValueError("observe requires a validated VisualFeature")
        self._last_timestamp_ms = timestamp_ms

        label_scores = {}
        label_support = {}
        ranked_by_label = {}
        for label_id, rows in self._label_rows.items():
            ranked = sorted(
                ((_feature_distance(feature, row.feature), row) for row in rows),
                key=lambda item: item[0],
            )
            ranked_by_label[label_id] = ranked
            distances = [distance for distance, _ in ranked]
            label_scores[label_id] = sum(distances[:MIN_EXAMPLES_PER_LABEL]) / MIN_EXAMPLES_PER_LABEL
            label_support[label_id] = sum(distance <= SUPPORT_RADIUS for distance in distances)
        ordered = sorted(label_scores, key=lambda label_id: (label_scores[label_id], label_id))
        best = ordered[0]
        best_distance = label_scores[best]
        second_distance = label_scores[ordered[1]]
        margin = second_distance - best_distance
        support_count = label_support[best]
        action_support_count = 0
        ambiguous = [
            label_id for label_id in ordered
            if label_scores[label_id] <= SUPPORT_RADIUS
            and label_support[label_id] >= MIN_PREDICTION_SUPPORT
        ]
        if len(ambiguous) >= 2 and margin < MIN_PREDICTION_MARGIN:
            status = "conflict"
        elif (support_count < MIN_PREDICTION_SUPPORT
              or best_distance > SUPPORT_RADIUS
              or margin < MIN_PREDICTION_MARGIN
              or best_distance > MAX_BEST_TO_SECOND_RATIO * second_distance):
            status = "unknown"
        else:
            status = "supported"

        shape_supported_rows = []
        if status == "supported":
            shape_cache = {}
            for distance, row in ranked_by_label[best]:
                if distance > SUPPORT_RADIUS:
                    continue
                feature_key = row.feature.luma_grid
                consistent = shape_cache.get(feature_key)
                if consistent is None:
                    consistent = _shape_consistent(feature, row.feature)
                    shape_cache[feature_key] = consistent
                if consistent:
                    shape_supported_rows.append(row)
            if len(shape_supported_rows) < MIN_PREDICTION_SUPPORT:
                status = "unknown"

        legacy = action_source is _LEGACY_ACTION_SOURCE
        selected = action_source if type(action_source) is str and action_source in ACTION_SOURCES else None
        supported_actions = [
            row.action for row in shape_supported_rows
            if row.action is not None and (legacy or (selected is not None and row.input_source == selected))
        ]
        action_support_count = len(supported_actions)
        if status != "supported":
            return VisualPrediction(
                status, None, None, None, support_count, best_distance, margin,
                self._normalized_region_anchor, action_support_count,
                selected, None if legacy else "label_" + status,
            )
        action, action_conflict_reason = _median_for_consistent_action_direction(
            supported_actions
        )
        reason = action_conflict_reason if legacy else None
        if not legacy:
            if selected is None:
                missing = action_source is None or (type(action_source) is str and action_source == "no_action")
                reason = "source_not_selected" if missing else "unsupported_source"
            else:
                reason = action_conflict_reason or (
                    "supported" if action is not None else "insufficient_source_support"
                )
        combined_action = None
        if include_combined_action:
            combined = [row.action for row in shape_supported_rows if row.action is not None]
            combined_action, _ = _median_for_consistent_action_direction(combined)
        return VisualPrediction(
            status, best, self._label_text[best], action,
            support_count, best_distance, margin, self._normalized_region_anchor,
            action_support_count, selected, reason, combined_action,
        )

    def to_dict(self) -> dict:
        document = {
            "schema": MODEL_SCHEMA,
            "algorithm": MODEL_ALGORITHM,
            "feature_schema": FEATURE_SCHEMA,
            "example_schema": EXAMPLE_SCHEMA,
            "normalized_region_anchor": list(self._normalized_region_anchor),
            "examples": [example.to_dict() for example in self._examples],
        }
        _ensure_json_size(document)
        return document

    @classmethod
    def from_dict(cls, value) -> VisualTeachingModel:
        if not isinstance(value, dict) or set(value) != _MODEL_KEYS:
            raise ValueError("Invalid visual model fields")
        if (value.get("schema") != MODEL_SCHEMA
                or value.get("algorithm") != MODEL_ALGORITHM
                or value.get("feature_schema") != FEATURE_SCHEMA
                or value.get("example_schema") != EXAMPLE_SCHEMA):
            raise ValueError("Unsupported visual teaching model schema")
        _ensure_json_size(value)
        rows = value["examples"]
        if not isinstance(rows, list):
            raise ValueError("Visual model examples must be an array")
        model = cls.fit(rows)
        if _region(value["normalized_region_anchor"]) != model.normalized_region_anchor:
            raise ValueError("Visual model region anchor does not match its examples")
        return model


# Signature: OpenAI-Codex_beta_scope_qa
# Signature: OpenAI-Codex
