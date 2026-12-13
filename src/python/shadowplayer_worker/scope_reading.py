"""Bounded local image summaries and explicit masked-PNG preparation. OpenAI-Codex_beta_reading."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import math
from typing import Literal


MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 8192
MAX_IMAGE_PIXELS = 16_000_000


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
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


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
    current = _pixel_only_rgba(masked_image)
    png_bytes = _encode_png(current)
    resized = False
    try:
        while len(png_bytes) > max_bytes:
            current_width, current_height = current.size
            if current_width == 1 and current_height == 1:
                raise ValueError("The sanitized PNG cannot fit within max_bytes")
            factor = min(0.9, math.sqrt(max_bytes / len(png_bytes)) * 0.9)
            new_size = _resized_dimensions(current_width, current_height, factor)
            if new_size == current.size:
                raise ValueError("The sanitized PNG cannot fit within max_bytes")
            reduced = current.resize(new_size, _pillow_image_module().Resampling.LANCZOS)
            current.close()
            current = _pixel_only_rgba(reduced)
            reduced.close()
            png_bytes = _encode_png(current)
            resized = True
        output_width, output_height = current.size
        return PreparedImage(
            output_width, output_height, png_bytes, width, height, resized,
        )
    finally:
        current.close()


def _visible_rgb(image):
    """Composite alpha on black so RGB hidden beneath zero alpha cannot affect diffs."""
    Image = _pillow_image_module()
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
    composited = Image.alpha_composite(background, rgba).convert("RGB")
    rgba.close()
    background.close()
    return composited


def _validate_grid(value, name: str) -> int:
    if type(value) is not int or value <= 0 or value > 64:
        raise ValueError(f"{name} must be an integer from 1 through 64")
    return value


def summarize_frame_changes(
    previous,
    current,
    *,
    grid_rows: int = 8,
    grid_columns: int = 8,
    threshold: int = 12,
) -> FrameSummary:
    """Summarize visible changes between same-sized local frames, without pixels."""
    from PIL import ImageChops, ImageStat

    width, height = _validate_image(
        current, max_dimension=MAX_IMAGE_DIMENSION, max_pixels=MAX_IMAGE_PIXELS,
    )
    rows = min(_validate_grid(grid_rows, "grid_rows"), height)
    columns = min(_validate_grid(grid_columns, "grid_columns"), width)
    if type(threshold) is not int or threshold < 0 or threshold > 254:
        raise ValueError("threshold must be an integer from 0 through 254")
    if previous is None:
        return FrameSummary(width, height, False, rows, columns, None, None, ())

    previous_width, previous_height = _validate_image(
        previous, max_dimension=MAX_IMAGE_DIMENSION, max_pixels=MAX_IMAGE_PIXELS,
    )
    if (previous_width, previous_height) != (width, height):
        raise ValueError("The previous and current frame dimensions must match")

    before = _visible_rgb(previous)
    after = _visible_rgb(current)
    difference = ImageChops.difference(before, after)
    before.close()
    after.close()
    red, green, blue = difference.split()
    max_channel_difference = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    red.close()
    green.close()
    blue.close()
    difference.close()

    regions = []
    changed_pixels = 0
    intensity_total = 0.0
    for row in range(rows):
        y0 = row * height // rows
        y1 = (row + 1) * height // rows
        for column in range(columns):
            x0 = column * width // columns
            x1 = (column + 1) * width // columns
            cell = max_channel_difference.crop((x0, y0, x1, y1))
            area = (x1 - x0) * (y1 - y0)
            mean_intensity = ImageStat.Stat(cell).mean[0] / 255.0
            changed_mask = cell.point(lambda value: 255 if value > threshold else 0)
            cell_changed = changed_mask.histogram()[255]
            intensity_total += mean_intensity * area
            changed_mask.close()
            cell.close()
            if cell_changed:
                ratio = cell_changed / area
                changed_pixels += cell_changed
                regions.append(RegionChange(
                    row, column, x0, y0, x1, y1, ratio, mean_intensity,
                ))

    max_channel_difference.close()
    changed_ratio = changed_pixels / (width * height)
    mean_intensity = intensity_total / (width * height)
    return FrameSummary(
        width, height, True, rows, columns, changed_ratio, mean_intensity,
        tuple(regions),
    )


# Signature: OpenAI-Codex_beta_reading
