"""Pure numeric sampling and calibration for explicitly selected color bars.

OpenAI-Codex_ml_practice
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from math import ceil, isfinite, sqrt
from statistics import median, median_low
from typing import Sequence

from PIL import Image


MIN_AXIS_LENGTH = 24
MAX_AXIS_LENGTH = 2048
MIN_SHORT_LENGTH = 4
MAX_SHORT_LENGTH = 128
MAX_REGION_PIXELS = 65_536
MIN_ASPECT_RATIO = 3.0
MIN_ANCHOR_DISTANCE = 80.0
MIN_COLOR_DISTANCE = 40.0
MIN_DISTANCE_MARGIN = 30.0
MIN_CLEAR_PIXEL_RATIO = 0.95
MIN_CONSISTENT_LINE_RATIO = 0.90
MAX_BOUNDARY_AMBIGUOUS_RUN = 2
MAX_BOUNDARY_SPREAD = 8
MAX_MASKS = 64
PROTOCOL_VERSION = "shadowplayer-explicit-bar-measurement/1"

DIRECTIONS = frozenset({
    "left_to_right", "right_to_left", "top_to_bottom", "bottom_to_top",
})
RGB = tuple[int, int, int]
Box = tuple[int, int, int, int]
_RECORD_SEAL = object()


class BarRefusal(ValueError):
    """A stable, machine-readable refusal with a short reason code."""

    __slots__ = ("_code",)

    def __init__(self, code: str):
        object.__setattr__(self, "_code", code)
        super().__init__(code)

    @property
    def code(self) -> str:
        return self._code


@dataclass(frozen=True, slots=True)
class Measurement:
    """Numeric fill and quality results; never contains image pixels."""

    filled_pixels: int
    axis_length: int
    ratio: float
    clear_pixel_ratio: float
    consistent_line_ratio: float
    boundary_spread_pixels: int
    ambiguous_pixels: int

    def __post_init__(self) -> None:
        if type(self.filled_pixels) is not int or type(self.axis_length) is not int:
            raise ValueError("Measurement pixel values must be integers")
        if not MIN_AXIS_LENGTH <= self.axis_length <= MAX_AXIS_LENGTH:
            raise ValueError("Measurement axis length is invalid")
        if not 0 <= self.filled_pixels <= self.axis_length:
            raise ValueError("Measurement fill count is invalid")
        if (type(self.boundary_spread_pixels) is not int or self.boundary_spread_pixels < 0
                or type(self.ambiguous_pixels) is not int or self.ambiguous_pixels < 0):
            raise ValueError("Measurement diagnostics are invalid")
        ratios = (self.ratio, self.clear_pixel_ratio, self.consistent_line_ratio)
        if any(type(value) is not float or not isfinite(value) or not 0.0 <= value <= 1.0
               for value in ratios):
            raise ValueError("Measurement ratios must be finite values in [0, 1]")
        if self.ratio != self.filled_pixels / self.axis_length:
            raise ValueError("Measurement ratio does not match its pixel count")

    def __deepcopy__(self, memo: dict[int, object]) -> Measurement:
        return self


@dataclass(frozen=True, slots=True)
class Sample:
    """An image-free preview of a user-selected, partially filled bar."""

    protocol: str
    region: Box
    direction: str
    axis_length: int
    short_length: int
    fill_rgb: RGB
    background_rgb: RGB
    preview: Measurement
    _seal: object = field(default=None, repr=False, compare=False)
    _integrity: str = field(default="", repr=False, compare=False)

    def __deepcopy__(self, memo: dict[int, object]) -> Sample:
        return self


@dataclass(frozen=True, slots=True)
class Calibration:
    """A sealed, image-free set of confirmed endpoint colors and geometry."""

    protocol: str
    region: Box
    direction: str
    axis_length: int
    short_length: int
    fill_rgb: RGB
    background_rgb: RGB
    roles_confirmed: bool
    preview: Measurement
    _seal: object = field(default=None, repr=False, compare=False)
    _integrity: str = field(default="", repr=False, compare=False)

    def __deepcopy__(self, memo: dict[int, object]) -> Calibration:
        return self


def _refuse(code: str) -> None:
    raise BarRefusal(code)


def _validate_box(box: object, width: int, height: int, code: str) -> Box:
    if type(box) is not tuple or len(box) != 4 or any(type(value) is not int for value in box):
        _refuse(code)
    x0, y0, x1, y1 = box
    if not (0 <= x0 <= width and 0 <= x1 <= width and 0 <= y0 <= height and 0 <= y1 <= height):
        _refuse("region_out_of_bounds" if code == "invalid_region" else code)
    if x0 >= x1 or y0 >= y1:
        _refuse(code)
    return x0, y0, x1, y1


def _dimensions(box: Box, direction: str) -> tuple[int, int]:
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    if direction in ("left_to_right", "right_to_left"):
        return width, height
    return height, width


def _validate_geometry(
    image: Image.Image,
    region: object,
    direction: object,
    masks: Sequence[Box],
) -> tuple[Box, int, int]:
    if not isinstance(image, Image.Image):
        _refuse("invalid_image")
    if image.mode not in ("RGB", "RGBA"):
        _refuse("unsupported_image_mode")
    if type(direction) is not str or direction not in DIRECTIONS:
        _refuse("invalid_direction")

    box = _validate_box(region, image.width, image.height, "invalid_region")
    if type(masks) not in (tuple, list):
        _refuse("invalid_masks")
    if len(masks) > MAX_MASKS:
        _refuse("invalid_masks")

    checked_masks = tuple(
        _validate_box(mask, image.width, image.height, "invalid_masks")
        for mask in masks
    )
    x0, y0, x1, y1 = box
    if any(max(x0, mx0) < min(x1, mx1) and max(y0, my0) < min(y1, my1)
           for mx0, my0, mx1, my1 in checked_masks):
        _refuse("mask_intersection")

    axis_length, short_length = _dimensions(box, direction)
    if not MIN_AXIS_LENGTH <= axis_length <= MAX_AXIS_LENGTH:
        _refuse("axis_length_out_of_range")
    if not MIN_SHORT_LENGTH <= short_length <= MAX_SHORT_LENGTH:
        _refuse("short_dimension_out_of_range")
    if axis_length / short_length < MIN_ASPECT_RATIO:
        _refuse("aspect_ratio_below_minimum")
    if axis_length * short_length > MAX_REGION_PIXELS:
        _refuse("region_pixel_limit_exceeded")
    return box, axis_length, short_length


def _oriented_region(image: Image.Image, region: Box, direction: str) -> Image.Image:
    cropped = image.crop(region)
    try:
        if image.mode == "RGBA":
            alpha = cropped.getchannel("A")
            try:
                if alpha.getextrema() != (255, 255):
                    _refuse("transparent_pixels")
            finally:
                alpha.close()
            rgb = cropped.convert("RGB")
        else:
            rgb = cropped.copy()
    finally:
        cropped.close()

    transpose = {
        "right_to_left": Image.Transpose.FLIP_LEFT_RIGHT,
        "top_to_bottom": Image.Transpose.ROTATE_90,
        "bottom_to_top": Image.Transpose.ROTATE_270,
    }.get(direction)
    if transpose is None:
        return rgb
    try:
        return rgb.transpose(transpose)
    finally:
        rgb.close()


def _rgb_samples(image: Image.Image) -> list[RGB]:
    raw = image.tobytes()
    return [
        (raw[offset], raw[offset + 1], raw[offset + 2])
        for offset in range(0, len(raw), 3)
    ]


def _median_rgb(pixels: Sequence[RGB]) -> RGB:
    if not pixels:
        _refuse("calibration_needs_two_visible_colors")
    channels = tuple(zip(*pixels))
    return tuple(int(round(median(channel))) for channel in channels)  # type: ignore[return-value]


def _color_distance(left: RGB, right: RGB) -> float:
    return sqrt(sum((left[index] - right[index]) ** 2 for index in range(3)))


def _anchor_clear_ratio(pixels: Sequence[RGB], anchor: RGB) -> float:
    if not pixels:
        return 0.0
    return sum(_color_distance(pixel, anchor) <= MIN_COLOR_DISTANCE for pixel in pixels) / len(pixels)


def _classify(pixel: RGB, fill_rgb: RGB, background_rgb: RGB) -> int:
    fill_distance = _color_distance(pixel, fill_rgb)
    background_distance = _color_distance(pixel, background_rgb)
    if fill_distance <= MIN_COLOR_DISTANCE and background_distance - fill_distance >= MIN_DISTANCE_MARGIN:
        return 1
    if background_distance <= MIN_COLOR_DISTANCE and fill_distance - background_distance >= MIN_DISTANCE_MARGIN:
        return 0
    return 2


def _scan_line(states: bytearray) -> tuple[int | None, str | None]:
    length = len(states)
    if all(state == 1 for state in states):
        return length, None
    if all(state == 0 for state in states):
        return 0, None

    seen_background = False
    seen_unknown = False
    for state in states:
        if state == 0:
            seen_background = True
        elif state == 1 and seen_background:
            return None, "non_monotone_or_reversed"
        elif state == 2:
            seen_unknown = True

    first_non_fill = next((index for index, state in enumerate(states) if state != 1), None)
    if first_non_fill is None or first_non_fill == 0:
        return None, "transition_not_located"
    boundary_states = states[first_non_fill:]
    unknown_count = 0
    index = 0
    while index < len(boundary_states) and boundary_states[index] == 2:
        unknown_count += 1
        index += 1
    if unknown_count > MAX_BOUNDARY_AMBIGUOUS_RUN:
        return None, "boundary_ambiguity_exceeded"
    if any(state != 0 for state in boundary_states[index:]):
        if not seen_unknown:
            return None, "non_monotone_or_reversed"
        return None, "ambiguity_away_from_boundary"
    return first_non_fill, None


def _measurement_from_oriented(
    oriented: Image.Image,
    axis_length: int,
    short_length: int,
    fill_rgb: RGB,
    background_rgb: RGB,
) -> Measurement:
    raw = oriented.tobytes()
    clear_pixels = 0
    ambiguous_pixels = 0
    valid_lines = 0
    boundaries: list[int] = []
    failure_reasons: dict[str, int] = {}

    for line in range(short_length):
        states = bytearray(axis_length)
        offset = line * axis_length * 3
        for position in range(axis_length):
            pixel_offset = offset + position * 3
            pixel = (raw[pixel_offset], raw[pixel_offset + 1], raw[pixel_offset + 2])
            state = _classify(pixel, fill_rgb, background_rgb)
            states[position] = state
            if state == 2:
                ambiguous_pixels += 1
            else:
                clear_pixels += 1

        boundary, reason = _scan_line(states)
        if reason == "non_monotone_or_reversed":
            _refuse(reason)
        if boundary is None:
            failure_reasons[reason or "invalid_scanline"] = failure_reasons.get(
                reason or "invalid_scanline", 0,
            ) + 1
            continue
        valid_lines += 1
        boundaries.append(boundary)

    total_pixels = axis_length * short_length
    clear_ratio = clear_pixels / total_pixels
    consistent_ratio = valid_lines / short_length
    if clear_ratio < MIN_CLEAR_PIXEL_RATIO:
        _refuse("insufficient_clear_pixels")
    if consistent_ratio < MIN_CONSISTENT_LINE_RATIO:
        if failure_reasons:
            _refuse(max(failure_reasons, key=failure_reasons.get))
        _refuse("inconsistent_scanlines")
    if not boundaries:
        _refuse("inconsistent_scanlines")

    spread = max(boundaries) - min(boundaries)
    maximum_spread = min(MAX_BOUNDARY_SPREAD, max(1, ceil(axis_length / 100)))
    if spread > maximum_spread:
        _refuse("boundary_spread_exceeded")
    filled_pixels = int(median_low(boundaries))
    if filled_pixels == 0 and (failure_reasons or any(boundary != 0 for boundary in boundaries)):
        _refuse("endpoint_contradiction")
    if filled_pixels == axis_length and (
            failure_reasons or any(boundary != axis_length for boundary in boundaries)):
        _refuse("endpoint_contradiction")
    if not 0 <= filled_pixels <= axis_length:
        _refuse("invalid_measurement")

    return Measurement(
        filled_pixels=filled_pixels,
        axis_length=axis_length,
        ratio=filled_pixels / axis_length,
        clear_pixel_ratio=clear_ratio,
        consistent_line_ratio=consistent_ratio,
        boundary_spread_pixels=spread,
        ambiguous_pixels=ambiguous_pixels,
    )


def _inspect_region(
    image: Image.Image,
    region: Box,
    direction: str,
    axis_length: int,
    short_length: int,
) -> tuple[RGB, RGB, Measurement]:
    oriented = _oriented_region(image, region, direction)
    try:
        endpoint_length = ceil(axis_length / 8)
        start_image = oriented.crop((0, 0, endpoint_length, short_length))
        try:
            start_pixels = _rgb_samples(start_image)
        finally:
            start_image.close()
        end_image = oriented.crop((axis_length - endpoint_length, 0, axis_length, short_length))
        try:
            end_pixels = _rgb_samples(end_image)
        finally:
            end_image.close()

        fill_rgb = _median_rgb(start_pixels)
        background_rgb = _median_rgb(end_pixels)
        anchor_distance = _color_distance(fill_rgb, background_rgb)
        if anchor_distance < 40.0:
            _refuse("calibration_needs_two_visible_colors")
        if anchor_distance < MIN_ANCHOR_DISTANCE:
            _refuse("calibration_contrast_below_minimum")
        if (_anchor_clear_ratio(start_pixels, fill_rgb) < MIN_CLEAR_PIXEL_RATIO
                or _anchor_clear_ratio(end_pixels, background_rgb) < MIN_CLEAR_PIXEL_RATIO):
            _refuse("calibration_endpoint_not_flat")

        preview = _measurement_from_oriented(
            oriented, axis_length, short_length, fill_rgb, background_rgb,
        )
        return fill_rgb, background_rgb, preview
    finally:
        oriented.close()


def _measurement_payload(measurement: Measurement) -> tuple[object, ...]:
    return (
        measurement.filled_pixels,
        measurement.axis_length,
        measurement.ratio,
        measurement.clear_pixel_ratio,
        measurement.consistent_line_ratio,
        measurement.boundary_spread_pixels,
        measurement.ambiguous_pixels,
    )


def _record_integrity(kind: str, protocol: str, region: Box, direction: str,
                      axis_length: int, short_length: int, fill_rgb: RGB,
                      background_rgb: RGB, preview: Measurement,
                      roles_confirmed: bool | None = None) -> str:
    payload = {
        "kind": kind,
        "protocol": protocol,
        "region": region,
        "direction": direction,
        "axis_length": axis_length,
        "short_length": short_length,
        "fill_rgb": fill_rgb,
        "background_rgb": background_rgb,
        "preview": _measurement_payload(preview),
        "roles_confirmed": roles_confirmed,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _new_sample(region: Box, direction: str, axis_length: int, short_length: int,
                fill_rgb: RGB, background_rgb: RGB, preview: Measurement) -> Sample:
    protocol = PROTOCOL_VERSION
    integrity = _record_integrity(
        "sample", protocol, region, direction, axis_length, short_length,
        fill_rgb, background_rgb, preview,
    )
    return Sample(protocol, region, direction, axis_length, short_length,
                  fill_rgb, background_rgb, preview, _RECORD_SEAL, integrity)


def _new_calibration(region: Box, direction: str, axis_length: int, short_length: int,
                     fill_rgb: RGB, background_rgb: RGB, preview: Measurement) -> Calibration:
    protocol = PROTOCOL_VERSION
    integrity = _record_integrity(
        "calibration", protocol, region, direction, axis_length, short_length,
        fill_rgb, background_rgb, preview, True,
    )
    return Calibration(protocol, region, direction, axis_length, short_length,
                       fill_rgb, background_rgb, True, preview, _RECORD_SEAL, integrity)


def _valid_calibration(calibration: Calibration) -> bool:
    try:
        if (type(calibration.protocol) is not str or calibration.protocol != PROTOCOL_VERSION
                or type(calibration.region) is not tuple
                or any(type(value) is not int for value in calibration.region)
                or len(calibration.region) != 4
                or type(calibration.direction) is not str or calibration.direction not in DIRECTIONS
                or type(calibration.axis_length) is not int
                or type(calibration.short_length) is not int
                or type(calibration.roles_confirmed) is not bool
                or type(calibration.preview) is not Measurement):
            return False
        for color in (calibration.fill_rgb, calibration.background_rgb):
            if (type(color) is not tuple or len(color) != 3
                    or any(type(channel) is not int or not 0 <= channel <= 255 for channel in color)):
                return False
        if calibration._seal is not _RECORD_SEAL:
            return False
        expected = _record_integrity(
            "calibration", calibration.protocol, calibration.region,
            calibration.direction, calibration.axis_length, calibration.short_length,
            calibration.fill_rgb, calibration.background_rgb, calibration.preview,
            calibration.roles_confirmed,
        )
        return calibration._integrity == expected
    except (AttributeError, TypeError, ValueError):
        return False


def sample_bar(image: Image.Image, region: Box, direction: str, *,
               masks: Sequence[Box] = ()) -> Sample:
    """Inspect a whole, selected partial bar and return an image-free preview."""
    box, axis_length, short_length = _validate_geometry(image, region, direction, masks)
    fill_rgb, background_rgb, preview = _inspect_region(
        image, box, direction, axis_length, short_length,
    )
    if preview.filled_pixels in (0, axis_length):
        _refuse("sample_requires_partial_fill")
    return _new_sample(box, direction, axis_length, short_length,
                       fill_rgb, background_rgb, preview)


def calibrate(image: Image.Image, region: Box, direction: str, *,
              roles_confirmed: bool, masks: Sequence[Box] = ()) -> Calibration:
    """Create sealed anchors only after explicit role confirmation and full-bar review."""
    box, axis_length, short_length = _validate_geometry(image, region, direction, masks)
    if type(roles_confirmed) is not bool or roles_confirmed is not True:
        _refuse("color_roles_not_confirmed")
    fill_rgb, background_rgb, preview = _inspect_region(
        image, box, direction, axis_length, short_length,
    )
    if preview.filled_pixels in (0, axis_length):
        _refuse("calibration_requires_partial_fill")
    return _new_calibration(box, direction, axis_length, short_length,
                            fill_rgb, background_rgb, preview)


def measure(image: Image.Image, calibration: Calibration, region: Box, *,
            masks: Sequence[Box] = ()) -> Measurement:
    """Measure a complete row under a verified, explicitly confirmed calibration."""
    if type(calibration) is not Calibration:
        _refuse("invalid_calibration")
    if not _valid_calibration(calibration):
        _refuse("invalid_calibration")
    if calibration.roles_confirmed is not True:
        _refuse("color_roles_not_confirmed")
    box, axis_length, short_length = _validate_geometry(
        image, region, calibration.direction, masks,
    )
    if box != calibration.region or (axis_length, short_length) != (
            calibration.axis_length, calibration.short_length):
        _refuse("selected_region_changed")

    oriented = _oriented_region(image, box, calibration.direction)
    try:
        return _measurement_from_oriented(
            oriented, axis_length, short_length,
            calibration.fill_rgb, calibration.background_rgb,
        )
    finally:
        oriented.close()


__all__ = (
    "BarRefusal", "Measurement", "Sample", "Calibration",
    "sample_bar", "calibrate", "measure",
)
