"""Local, read-only observation location previews. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass
import math

if __package__:
    from .scope_reading import ScopeReadingVerification, VerifiedObservation
else:
    from scope_reading import ScopeReadingVerification, VerifiedObservation

MAX_DIMENSION = 8192
MAX_PIXELS = 16_000_000
MAX_MASKS = 64
MAX_DISPLAY = (1024, 768)

_MESSAGES = {
    "invalid": "The location is invalid. Review the current result again.",
    "no_result": "There is no reviewed result to locate.",
    "text_only": "Text-only requests have no image to locate.",
    "refused": "The request returned no usable image observations.",
    "masked": "The selected region touches an excluded area.",
    "blocked": "The selected region was blocked by its mask.",
    "stale": "The frame or selection changed. Open the current result again.",
    "render_failed": "The location preview could not be displayed safely.",
}


class LocatorError(ValueError):
    """A fixed, non-sensitive location failure."""

    def __init__(self, code):
        self.code = code if code in _MESSAGES else "invalid"
        super().__init__(_MESSAGES[self.code])


def _fail(code="invalid"):
    raise LocatorError(code)


def _size(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(v) is not int or not 1 <= v <= MAX_DIMENSION for v in value)
            or value[0] * value[1] > MAX_PIXELS):
        _fail()
    return tuple(value)


def _box(value, size):
    if (not isinstance(value, (tuple, list)) or len(value) != 4
            or any(type(v) is not int for v in value)):
        _fail()
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= size[0] and 0 <= y0 < y1 <= size[1]):
        _fail()
    return tuple(value)


def _masks(value, size):
    if not isinstance(value, (tuple, list)) or len(value) > MAX_MASKS:
        _fail()
    return tuple(_box(mask, size) for mask in value)


def _intersects(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


@dataclass(frozen=True, slots=True)
class Location:
    """Geometry and review status only. No image or recognized text is retained."""

    kind: str
    index: int
    box: tuple[int, int, int, int]
    source_size: tuple[int, int]
    masks: tuple[tuple[int, int, int, int], ...]
    result_identity: int
    status: str
    confidence: float | None = None
    label: str | None = None
    support_count: int | None = None


def _location(kind, index, box, size, masks, result, status, **details):
    size = _size(size)
    box = _box(box, size)
    masks = _masks(masks, size)
    if any(_intersects(box, mask) for mask in masks):
        _fail("masked")
    if type(index) is not int or not 0 <= index <= 2_147_483_647:
        _fail()
    return Location(kind, index, box, size, masks, id(result), status, **details)


def ai_location(verification, observation, *, modality, source_size, masks=()):
    """Locate one verified source box. The caller must bind the current request."""
    if modality == "text":
        _fail("text_only")
    if modality not in ("vision", "scope_reading"):
        _fail()
    if verification is None or observation is None:
        _fail("no_result")
    if (not isinstance(verification, ScopeReadingVerification)
            or not isinstance(observation, VerifiedObservation)
            or not any(row is observation for row in verification.observations)):
        _fail("stale")
    if observation.kind not in ("text", "event"):
        _fail()
    confidence = observation.confidence
    if (type(confidence) not in (int, float) or not 0 <= confidence <= 1
            or not math.isfinite(confidence)):
        _fail()
    reasons = observation.reasons
    if "numeric-conflict" in reasons:
        status = "numeric_conflict"
    elif "low-confidence" in reasons:
        status = "low_evidence"
    elif not observation.adoptable or not verification.evidence_sufficient:
        status = "unconfirmed"
    else:
        status = "model_reported"
    return _location(observation.kind, observation.index, observation.source_box,
                     source_size, masks, verification, status, confidence=float(confidence))


def screen_location(snapshot, item, *, source_size, masks=()):
    """Locate one item from an already validated, explicitly reviewed snapshot.

    The caller must validate the snapshot against the current review context.
    """
    if snapshot is None or item is None:
        _fail("no_result")
    size = _size(source_size)
    masks = _masks(masks, size)
    items = getattr(snapshot, "items", None)
    if (not isinstance(items, (tuple, list)) or getattr(snapshot, "frame_size", None) != size
            or getattr(snapshot, "masks", None) != tuple(sorted(masks))
            or not any(row is item for row in items)):
        _fail("stale")
    status = getattr(item, "review_status", None)
    if status == "blocked":
        _fail("blocked")
    if status not in ("supported", "unknown", "conflict", "manual_review"):
        _fail()
    label = count = None
    if status == "supported":
        label = getattr(item, "confirmed_label", None)
        count = getattr(item, "support_count", None)
        if (type(label) is not str or not 1 <= len(label) <= 32
                or not label.isprintable() or type(count) is not int or count < 2
                or getattr(item, "model_status", None) != "supported"):
            _fail()
    return _location("screen", getattr(item, "slot", None), getattr(item, "pixel_region", None),
                     size, masks, snapshot, status, label=label, support_count=count)


def describe_location(location):
    """Describe geometry and review status without copying recognized text."""
    if not isinstance(location, Location):
        _fail()
    status = {
        "supported": "The local model supports this label.",
        "unknown": "The local model could not identify this region.",
        "conflict": "The local examples conflict. Check this region manually.",
        "manual_review": "Check this region manually.",
        "numeric_conflict": "The reported values conflict. Check the region manually.",
        "low_evidence": "The reported confidence is low. Check the region manually.",
        "unconfirmed": "This observation is unconfirmed. Check it manually.",
        "model_reported": "The model reported this region. Check it manually.",
    }.get(location.status)
    if status is None:
        _fail()
    width, height = location.source_size
    kind = "Project region" if location.kind == "screen" else location.kind.title()
    number = location.index if location.kind == "screen" else location.index + 1
    x0, y0, x1, y1 = location.box
    lines = [f"{kind} {number} on a {width} × {height} frame.",
             f"Source region starts at ({x0}, {y0}) and ends before ({x1}, {y1}).",
             f"Size {x1 - x0} × {y1 - y0} pixels.", status]
    if location.confidence is not None:
        lines.append(f"Model-reported confidence {location.confidence:.2f}.")
    if location.label is not None and location.status == "supported":
        lines.append(f"Confirmed label {location.label}. Supporting examples {location.support_count}.")
    return " ".join(lines)


@dataclass(frozen=True, slots=True)
class LocationBinding:
    """Identity facts for one current page, selection and authorized frame."""

    page: str
    source_generation: int
    scope_revision: int
    frame_id: int
    captured_at_ms: int
    frame_identity: int
    frame_size: tuple[int, int]
    masks: tuple[tuple[int, int, int, int], ...]
    result_identity: int
    selection_revision: int
    kind: str
    index: int

    def __post_init__(self):
        if self.page not in ("monitor", "ai_assist") or self.kind not in ("screen", "text", "event"):
            _fail()
        if any(type(n) is not int or n < 0 for n in (
                self.source_generation, self.scope_revision, self.captured_at_ms,
                self.selection_revision, self.index)):
            _fail()
        if any(type(n) is not int or n <= 0 for n in (
                self.frame_id, self.frame_identity, self.result_identity)):
            _fail()
        size = _size(self.frame_size)
        object.__setattr__(self, "frame_size", size)
        object.__setattr__(self, "masks", _masks(self.masks, size))


class LocationSession:
    """Reject delayed callbacks after any change, including a change back."""

    def __init__(self):
        self._serial = 0
        self._binding = None

    def clear(self):
        self._serial += 1
        self._binding = None

    def begin(self, binding, *, authorized, paused, focused):
        self.clear()
        if (not isinstance(binding, LocationBinding) or authorized is not True
                or paused is not True or focused is not True):
            _fail("stale")
        self._binding = binding
        return self._serial

    def current(self, ticket, binding, *, authorized, paused, focused):
        if type(ticket) is not int or ticket != self._serial or self._binding is None:
            return False
        if (not isinstance(binding, LocationBinding) or binding != self._binding
                or authorized is not True or paused is not True or focused is not True):
            self.clear()
            return False
        return True


def _display_size(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(v) is not int or not 4 <= v <= limit
                   for v, limit in zip(value, MAX_DISPLAY))):
        _fail()
    return tuple(value)


def _viewport(size, box, limit):
    """Fit the source unless the selected pixels need a closer view."""
    width, height = size
    scale = min(1, limit[0] / width, limit[1] / height)
    fit = max(1, int(width * scale)), max(1, int(height * scale))
    if ((box[2] - box[0]) * fit[0] >= 3 * width
            and (box[3] - box[1]) * fit[1] >= 3 * height):
        return (0, 0, width, height), fit
    # A thin region may need zoom on only one axis.
    zoom = min(4, max(1, math.ceil(3 / (box[2] - box[0])),
                      math.ceil(3 / (box[3] - box[1]))))
    vw, vh = min(width, max(1, limit[0] // zoom)), min(height, max(1, limit[1] // zoom))
    left = max(0, min(width - vw, (box[0] + box[2] - vw) // 2))
    top = max(0, min(height - vh, (box[1] + box[3] - vh) // 2))
    viewport = left, top, left + vw, top + vh
    scale = min(limit[0] / vw, limit[1] / vh, zoom)
    return viewport, (max(1, int(vw * scale)), max(1, int(vh * scale)))


def _project(box, viewport, display):
    """Project clipped half-open bounds outward using integer arithmetic."""
    x0, y0 = max(box[0], viewport[0]), max(box[1], viewport[1])
    x1, y1 = min(box[2], viewport[2]), min(box[3], viewport[3])
    if x0 >= x1 or y0 >= y1:
        return None
    vw, vh = viewport[2] - viewport[0], viewport[3] - viewport[1]
    dw, dh = display
    return ((x0 - viewport[0]) * dw // vw, (y0 - viewport[1]) * dh // vh,
            ((x1 - viewport[0]) * dw + vw - 1) // vw,
            ((y1 - viewport[1]) * dh + vh - 1) // vh)


@dataclass(slots=True)
class RenderedLocation:
    """An owned display copy. The caller must close it when the preview closes."""

    image: object
    viewport: tuple[int, int, int, int]
    source_size: tuple[int, int]
    partial: bool

    def close(self):
        self.image.close()


def render_location(image, location, *, max_size=(640, 360)):
    """Render only a disposable copy of the current, already masked frame."""
    output = None
    try:
        from PIL import Image, ImageDraw

        if not isinstance(location, Location) or not isinstance(image, Image.Image):
            _fail()
        size = _size(image.size)
        if size != location.source_size:
            _fail("stale")
        box = _box(location.box, size)
        masks = _masks(location.masks, size)
        if any(_intersects(box, mask) for mask in masks):
            _fail("masked")
        viewport, display = _viewport(size, box, _display_size(max_size))
        projected = _project(box, viewport, display)
        if projected is None:
            _fail("render_failed")
        # A fresh RGB image drops metadata and composites hidden alpha on black.
        with image.convert("RGBA") as rgba, rgba.getchannel("A") as alpha:
            with Image.new("RGB", size, (0, 0, 0)) as clean:
                clean.paste(rgba, mask=alpha)
                draw = ImageDraw.Draw(clean)
                for x0, y0, x1, y1 in masks:
                    draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=(0, 0, 0))
                with clean.crop(viewport) as crop:
                    output = crop.resize(display, Image.Resampling.NEAREST)
        x0, y0, x1, y1 = projected
        # Draw only real box edges when the close view clips a long region.
        color = (255, 220, 0)
        edges = []
        if box[0] >= viewport[0]:
            edges.append((x0, y0, x0, y1 - 1))
        if box[2] <= viewport[2]:
            edges.append((x1 - 1, y0, x1 - 1, y1 - 1))
        if box[1] >= viewport[1]:
            edges.append((x0, y0, x1 - 1, y0))
        if box[3] <= viewport[3]:
            edges.append((x0, y1 - 1, x1 - 1, y1 - 1))
        draw = ImageDraw.Draw(output)
        with Image.new("L", display, 0) as marker:
            marker_draw = ImageDraw.Draw(marker)
            for edge in edges:
                draw.line(edge, fill=color)
                marker_draw.line(edge, fill=255)
            # Round masks outward again after scaling and drawing the outline.
            for mask in masks:
                projected_mask = _project(mask, viewport, display)
                if projected_mask is not None:
                    a, b, c, d = projected_mask
                    bounds = (a, b, c - 1, d - 1)
                    draw.rectangle(bounds, fill=(0, 0, 0))
                    marker_draw.rectangle(bounds, fill=0)
            if marker.getbbox() is None:
                _fail("masked")
        partial = (box[0] < viewport[0] or box[1] < viewport[1]
                   or box[2] > viewport[2] or box[3] > viewport[3])
        return RenderedLocation(output, viewport, size, partial)
    except LocatorError:
        if output is not None:
            output.close()
        raise
    except Exception:
        if output is not None:
            output.close()
        raise LocatorError("render_failed") from None


def render_current_location(session, ticket, binding, image, location, *, current_state,
                            renderer=None):
    """Check the live state before and after rendering. Close stale copies."""
    def current():
        try:
            live, authorized, paused, focused = current_state()
            valid = (session.current(ticket, live, authorized=authorized, paused=paused, focused=focused)
                     and live == binding and id(image) == binding.frame_identity
                     and image.size == binding.frame_size and isinstance(location, Location)
                     and location.result_identity == binding.result_identity
                     and (location.kind, location.index) == (binding.kind, binding.index)
                     and location.source_size == binding.frame_size and location.masks == binding.masks)
        except Exception:
            valid = False
        if not valid:
            session.current(ticket, None, authorized=False, paused=False, focused=False)
        return valid

    if not current():
        _fail("stale")
    try:
        result = (renderer or render_location)(image, location)
    except Exception:
        session.current(ticket, None, authorized=False, paused=False, focused=False)
        raise
    if not current():
        result.close()
        _fail("stale")
    return result


# Signature: OpenAI-Codex
