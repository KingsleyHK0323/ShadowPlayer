"""Bounded offline reading of explicitly taught, equal-width digit strips.

OpenAI-Codex_Source_Code_01
OpenAI-Codex_SourceCode05
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PIL import Image


Box = tuple[int, int, int, int]
DigitStatus = Literal["known", "unknown", "conflict"]

ERROR_CODES = frozenset({
    "region", "masked", "image", "digits", "frame", "limit", "settings",
})
DIRECTIONS = frozenset({"left_to_right", "right_to_left"})
MAX_IMAGE_DIMENSION = 4096
MAX_IMAGE_PIXELS = 16_777_216
MIN_CELL_WIDTH = 8
MAX_CELL_WIDTH = 128
MIN_CELL_HEIGHT = 8
MAX_CELL_HEIGHT = 128
MAX_REGION_PIXELS = 131_072
MAX_MASKS = 64
MAX_CONFIRMED_FRAMES = 128
MAX_STORED_FEATURES = MAX_CONFIRMED_FRAMES * 8
FEATURE_WIDTH = 16
FEATURE_HEIGHT = 24
MIN_CONTRAST = 32
MIN_FOREGROUND_RATIO = 0.02
MAX_FOREGROUND_RATIO = 0.72
MAX_MATCH_DISTANCE = 8
MIN_CONFLICT_MARGIN = 6
MAX_SAME_FRAME_VARIATION = 48


class DigitStripError(ValueError):
    """A refusal with one stable, non-sensitive code."""

    __slots__ = ("_code",)

    def __init__(self, code: str):
        if type(code) is not str or code not in ERROR_CODES:
            raise ValueError("Unsupported digit-strip error code")
        self._code = code
        super().__init__(code)

    @property
    def code(self) -> str:
        return self._code


@dataclass(frozen=True, slots=True)
class DigitReading:
    """A bounded result; unknown cells never become zero."""

    status: DigitStatus
    value: str | None
    cells: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.status not in ("known", "unknown", "conflict"):
            raise ValueError("Unsupported digit reading status")
        if type(self.cells) is not tuple or not 1 <= len(self.cells) <= 8:
            raise ValueError("Digit reading cells are invalid")
        if any(type(cell) is not str or cell not in "0123456789?!" or len(cell) != 1
               for cell in self.cells):
            raise ValueError("Digit reading cell is invalid")
        complete = all(cell in "0123456789" for cell in self.cells)
        expected_status = (
            "known" if complete else
            "conflict" if "!" in self.cells else "unknown"
        )
        if self.status != expected_status:
            raise ValueError("Digit reading status does not match its cells")
        expected_value = "".join(self.cells) if complete else None
        if self.value != expected_value:
            raise ValueError("Digit reading value does not match its cells")


@dataclass(frozen=True, slots=True)
class _Feature:
    bits: bytes
    aspect_milli: int


def _refuse(code: str) -> None:
    raise DigitStripError(code)


def unresolved_cell_positions(
    reading: DigitReading, *, direction: str,
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Return one-based unknown and conflicting physical cell numbers, left to right."""
    if (
        type(reading) is not DigitReading
        or type(direction) is not str
        or direction not in DIRECTIONS
    ):
        _refuse("digits")
    unknown: list[int] = []
    conflicts: list[int] = []
    cell_count = len(reading.cells)
    for logical_index, cell in enumerate(reading.cells):
        physical_position = (
            logical_index + 1 if direction == "left_to_right"
            else cell_count - logical_index
        )
        if cell == "?":
            unknown.append(physical_position)
        elif cell == "!":
            conflicts.append(physical_position)
    return tuple(sorted(unknown)), tuple(sorted(conflicts))


def _box(value: object, width: int, height: int, code: str) -> Box:
    if (type(value) is not tuple or len(value) != 4
            or any(type(item) is not int for item in value)):
        _refuse(code)
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        _refuse(code)
    return x0, y0, x1, y1


def _settings(
    image: object,
    region: object,
    count: object,
    direction: object,
    frame_id: object,
    masks: object,
) -> tuple[Image.Image, Box, int, str, int, tuple[Box, ...], tuple[object, ...]]:
    if not isinstance(image, Image.Image):
        _refuse("image")
    try:
        width, height = image.size
        mode = image.mode
    except (AttributeError, TypeError, ValueError):
        _refuse("image")
    if (mode not in ("RGB", "RGBA")
            or type(width) is not int or type(height) is not int
            or not 1 <= width <= MAX_IMAGE_DIMENSION
            or not 1 <= height <= MAX_IMAGE_DIMENSION
            or width * height > MAX_IMAGE_PIXELS):
        _refuse("image")
    if type(frame_id) is not int or frame_id <= 0:
        _refuse("frame")
    if (type(count) is not int or not 1 <= count <= 8
            or type(direction) is not str or direction not in DIRECTIONS):
        _refuse("settings")
    checked_region = _box(region, width, height, "region")
    x0, y0, x1, y1 = checked_region
    region_width, region_height = x1 - x0, y1 - y0
    if (region_width % count != 0
            or not MIN_CELL_WIDTH <= region_width // count <= MAX_CELL_WIDTH
            or not MIN_CELL_HEIGHT <= region_height <= MAX_CELL_HEIGHT
            or region_width * region_height > MAX_REGION_PIXELS):
        _refuse("region")
    if type(masks) not in (tuple, list) or len(masks) > MAX_MASKS:
        _refuse("masked")
    checked_masks = tuple(sorted({
        _box(mask, width, height, "masked") for mask in masks
    }))
    for mx0, my0, mx1, my1 in checked_masks:
        if max(x0, mx0) < min(x1, mx1) and max(y0, my0) < min(y1, my1):
            _refuse("masked")
    key: tuple[object, ...] = (
        checked_region, count, direction, checked_masks, image.size, mode,
    )
    return image, checked_region, count, direction, frame_id, checked_masks, key


def _cell_feature(image: Image.Image, region: Box) -> _Feature | None:
    x0, y0, x1, y1 = region
    owned: list[Image.Image] = []
    try:
        cell = image.crop(region)
        owned.append(cell)
        if image.mode == "RGBA":
            alpha = cell.getchannel("A")
            owned.append(alpha)
            if alpha.getextrema() != (255, 255):
                _refuse("image")
        gray = cell.convert("L")
        owned.append(gray)
        low, high = gray.getextrema()
        span = high - low
        if span < MIN_CONTRAST:
            return None
        normalized = gray.point(lambda value: ((value - low) * 255) // span)
        owned.append(normalized)
        dark = normalized.point(lambda value: 255 if value < 128 else 0)
        owned.append(dark)
        dark_count = dark.histogram()[255]
        total = (x1 - x0) * (y1 - y0)
        if dark_count == total - dark_count:
            return None
        if dark_count < total - dark_count:
            foreground = dark
        else:
            foreground = dark.point(lambda value: 255 - value)
            owned.append(foreground)
        foreground_count = foreground.histogram()[255]
        ratio = foreground_count / total
        if not MIN_FOREGROUND_RATIO <= ratio <= MAX_FOREGROUND_RATIO:
            return None
        bounds = foreground.getbbox()
        if bounds is None:
            return None
        bx0, by0, bx1, by1 = bounds
        content_width, content_height = bx1 - bx0, by1 - by0
        if content_width <= 0 or content_height <= 0:
            return None
        content = foreground.crop(bounds)
        owned.append(content)
        scale = min(12 / content_width, 20 / content_height)
        output_width = max(1, min(12, round(content_width * scale)))
        output_height = max(1, min(20, round(content_height * scale)))
        resized = content.resize(
            (output_width, output_height), Image.Resampling.LANCZOS,
        )
        owned.append(resized)
        thresholded = resized.point(lambda value: 255 if value >= 128 else 0)
        owned.append(thresholded)
        canvas = Image.new("L", (FEATURE_WIDTH, FEATURE_HEIGHT), 0)
        owned.append(canvas)
        canvas.paste(
            thresholded,
            ((FEATURE_WIDTH - output_width) // 2,
             (FEATURE_HEIGHT - output_height) // 2),
        )
        pixels = canvas.tobytes()
        packed = bytearray((len(pixels) + 7) // 8)
        for index, value in enumerate(pixels):
            if value >= 128:
                packed[index // 8] |= 1 << (7 - index % 8)
        aspect_milli = round(content_width * 1000 / content_height)
        return _Feature(bytes(packed), aspect_milli)
    except DigitStripError:
        raise
    except (OSError, TypeError, ValueError, MemoryError):
        _refuse("image")
    finally:
        for item in reversed(owned):
            item.close()


def _distance(first: _Feature, second: _Feature) -> int:
    pixel_distance = sum(
        (left ^ right).bit_count()
        for left, right in zip(first.bits, second.bits)
    )
    aspect_distance = min(32, abs(first.aspect_milli - second.aspect_milli) // 40)
    return pixel_distance + aspect_distance


class DigitStripReader:
    """Keep only bounded user-confirmed shape summaries for one UI-owned scope."""

    def __init__(self) -> None:
        self._settings_key: tuple[object, ...] | None = None
        self._last_frame_id = 0
        self._confirmed_frame_count = 0
        self._stored_feature_count = 0
        self._samples: dict[str, list[tuple[_Feature, int]]] = {
            digit: [] for digit in "0123456789"
        }

    def clear(self) -> None:
        """Discard all features, settings, and frame ordering metadata."""
        self._settings_key = None
        self._last_frame_id = 0
        self._confirmed_frame_count = 0
        self._stored_feature_count = 0
        self._samples = {digit: [] for digit in "0123456789"}

    def confirmed_frame_counts(self) -> tuple[int, ...]:
        """Return per-digit distinct confirmed-frame counts, not confidence."""
        return tuple(
            len({frame_id for _feature, frame_id in self._samples[digit]})
            for digit in "0123456789"
        )

    def confirmed_frame_ids(self) -> tuple[int, ...]:
        """Return sorted IDs that still contribute confirmed digit features."""
        return tuple(sorted({
            frame_id
            for samples in self._samples.values()
            for _feature, frame_id in samples
        }))

    def undo_last_confirmation(self, expected_frame_id: int) -> None:
        """Remove the latest confirmation without lowering the frame high-water mark."""
        if type(expected_frame_id) is not int:
            _refuse("frame")
        frame_ids = self.confirmed_frame_ids()
        if not frame_ids or expected_frame_id != frame_ids[-1]:
            _refuse("frame")
        try:
            updated_samples = {
                digit: [
                    (feature, frame_id)
                    for feature, frame_id in samples
                    if frame_id != expected_frame_id
                ]
                for digit, samples in self._samples.items()
            }
        except MemoryError:
            _refuse("limit")
        removed_features = sum(
            len(self._samples[digit]) - len(updated_samples[digit])
            for digit in "0123456789"
        )
        if removed_features <= 0:
            _refuse("frame")
        self._samples = updated_samples
        self._stored_feature_count -= removed_features
        self._confirmed_frame_count -= 1

    def _validate_current(self, key: tuple[object, ...], frame_id: int) -> None:
        if self._settings_key is not None and self._settings_key != key:
            _refuse("settings")
        if frame_id <= self._last_frame_id:
            _refuse("frame")

    @staticmethod
    def _cell_boxes(region: Box, count: int, direction: str) -> tuple[Box, ...]:
        x0, y0, x1, y1 = region
        cell_width = (x1 - x0) // count
        indices = range(count) if direction == "left_to_right" else range(count - 1, -1, -1)
        return tuple(
            (x0 + index * cell_width, y0,
             x0 + (index + 1) * cell_width, y1)
            for index in indices
        )

    def confirm(
        self,
        image: Image.Image,
        region: Box,
        digits: str,
        *,
        count: int,
        direction: str,
        frame_id: int,
        masks: tuple[Box, ...] = (),
    ) -> None:
        """Atomically confirm one full, visible strip from a new frame."""
        request = _settings(image, region, count, direction, frame_id, masks)
        image, checked_region, count, direction, frame_id, _masks, key = request
        if type(digits) is not str or len(digits) != count or any(
                character < "0" or character > "9" for character in digits):
            _refuse("digits")
        self._validate_current(key, frame_id)
        if self._confirmed_frame_count >= MAX_CONFIRMED_FRAMES:
            _refuse("limit")
        distinct_digits = tuple(dict.fromkeys(digits))
        if self._stored_feature_count + len(distinct_digits) > MAX_STORED_FEATURES:
            _refuse("limit")
        features: list[_Feature] = []
        for cell_box in self._cell_boxes(checked_region, count, direction):
            feature = _cell_feature(image, cell_box)
            if feature is None:
                _refuse("image")
            features.append(feature)
        first_feature_by_digit: dict[str, _Feature] = {}
        for digit, feature in zip(digits, features):
            previous = first_feature_by_digit.get(digit)
            if previous is None:
                first_feature_by_digit[digit] = feature
            elif _distance(previous, feature) > MAX_SAME_FRAME_VARIATION:
                _refuse("digits")
        if len(first_feature_by_digit) != len(distinct_digits):
            _refuse("digits")

        try:
            updated_samples = self._samples.copy()
            for digit, feature in first_feature_by_digit.items():
                updated_samples[digit] = [
                    *self._samples[digit], (feature, frame_id),
                ]
        except MemoryError:
            _refuse("limit")
        self._samples = updated_samples
        if self._settings_key is None:
            self._settings_key = key
        self._stored_feature_count += len(first_feature_by_digit)
        self._confirmed_frame_count += 1
        self._last_frame_id = frame_id

    def _classify(self, feature: _Feature) -> str:
        candidates: list[tuple[int, str, int]] = []
        for digit, samples in self._samples.items():
            if not samples:
                continue
            distances = tuple(
                (_distance(feature, sample), frame)
                for sample, frame in samples
            )
            distance = min(value for value, _frame in distances)
            support = len({
                frame for value, frame in distances
                if value <= MAX_MATCH_DISTANCE
            })
            candidates.append((distance, digit, support))
        if not candidates:
            return "?"
        candidates.sort(key=lambda item: (item[0], item[1]))
        best_distance, best_digit, best_support = candidates[0]
        second_distance = candidates[1][0] if len(candidates) > 1 else None
        if best_distance > MAX_MATCH_DISTANCE:
            return "?"
        if (second_distance is not None
                and second_distance <= MAX_MATCH_DISTANCE
                and second_distance <= best_distance + MIN_CONFLICT_MARGIN):
            return "!"
        if best_support < 2:
            return "?"
        return best_digit

    def read(
        self,
        image: Image.Image,
        region: Box,
        *,
        count: int,
        direction: str,
        frame_id: int,
        masks: tuple[Box, ...] = (),
    ) -> DigitReading:
        """Read a newer frame conservatively without changing the learned shapes."""
        request = _settings(image, region, count, direction, frame_id, masks)
        image, checked_region, count, direction, frame_id, _masks, key = request
        self._validate_current(key, frame_id)
        cells: list[str] = []
        for cell_box in self._cell_boxes(checked_region, count, direction):
            feature = _cell_feature(image, cell_box)
            cells.append("?" if feature is None else self._classify(feature))
        cell_tuple = tuple(cells)
        if all(cell in "0123456789" for cell in cell_tuple):
            result = DigitReading("known", "".join(cell_tuple), cell_tuple)
        elif "!" in cell_tuple:
            result = DigitReading("conflict", None, cell_tuple)
        else:
            result = DigitReading("unknown", None, cell_tuple)
        if self._settings_key is None:
            self._settings_key = key
        self._last_frame_id = frame_id
        return result
