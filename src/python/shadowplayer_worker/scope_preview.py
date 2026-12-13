"""Retain a bounded Windows preview and inspect Signal Catch pixels locally.

Analysis reads only the selected 480x300 preview and an optional local ZIP model.
OpenAI-Codex
"""

from __future__ import annotations

import argparse
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
from datetime import datetime
import json
from math import isfinite
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
import webbrowser

ANALYSIS_SIZE = (480, 300)
APP_PREFERENCE_SCHEMA = "shadowplayer-app-preferences/1"
HOME_PANEL_MODES = {"quick_links", "recent_projects"}
APP_PAGE_IDS = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")
APP_PAGE_LABELS = {
    "home": "Home",
    "monitor": "Game Monitor",
    "teach": "Teach",
    "imitate": "Imitate",
    "ai_assist": "AI assist",
    "learning_data": "Learning data",
}
HOME_SECTION_LABELS = (
    ("overview", "Overview"),
    ("learning", "Learning and AI"),
    ("scope", "Safety and scope"),
)
UI_TEST_SCREEN2_ARGUMENT = "--ui-test-screen2"
UI_TEST_SCREEN2_TITLE = "ShadowPlayer UI Test — Screen 2"
UI_TEST_SCREEN2_GEOMETRY = "1600x900+2000+50"
MAX_MONITOR_LOG_LINES = 200


def append_bounded_log(lines, entry, maximum=MAX_MONITOR_LOG_LINES):
    """Append one local event while keeping the exportable log within its bound."""
    if (type(lines) is not list or type(entry) is not str or not entry
            or type(maximum) is not int or maximum < 1):
        raise ValueError("Invalid bounded log entry")
    lines.append(entry)
    del lines[:-maximum]


def parse_startup_options(argv=None):
    """Parse the hidden, isolated UI placement option without changing normal launch behavior."""
    parser = argparse.ArgumentParser(prog="shadowplayer-scope-preview")
    parser.add_argument(UI_TEST_SCREEN2_ARGUMENT, action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def window_presentation(ui_test_screen2=False):
    """Return the window title and geometry for a normal or Screen 2 test launch."""
    if ui_test_screen2:
        return UI_TEST_SCREEN2_TITLE, UI_TEST_SCREEN2_GEOMETRY
    return "ShadowPlayer", "1600x900"


def page_transition_actions(previous, target):
    """Return the cleanup or restore actions required before changing app pages."""
    if target not in APP_PAGE_IDS:
        raise ValueError("Unknown ShadowPlayer page")
    if previous == target:
        return ()
    actions = []
    if previous in ("teach", "imitate"):
        actions.append("stop_play")
    if previous == "monitor" and target == "ai_assist":
        actions.append("pause_scope")
    elif previous in ("monitor", "ai_assist") and target not in ("monitor", "ai_assist"):
        actions.append("clear_scope")
    elif previous == "ai_assist" and target == "monitor":
        actions.append("restore_scope")
    return tuple(actions)


def format_example_removal_status(removed_count, ai_removed, remaining_count,
                                  play_style_ready, temporal_available):
    """Describe the reviewed-row removal outcome without mislabeling manual data as AI."""
    if remaining_count == 0:
        if ai_removed:
            return (
                "All selected reviewed AI labels were withdrawn. No training rows remain; "
                "PlayStyle Imitate is disabled."
            )
        return (
            f"Removed {removed_count} selected example(s). No training rows remain; "
            "PlayStyle Imitate is disabled."
        )
    message = f"Removed {removed_count} example(s) and rebuilt the remaining policy data. "
    if not play_style_ready:
        message += "The PlayStyle model is untrained; PlayStyle Imitate stays disabled. "
    message += (
        "The temporal model is unavailable." if not temporal_available else
        "The temporal policy was rebuilt from its retained labeled rows."
    )
    return message


@dataclass(frozen=True)
class AnalysisResult:
    source: str
    source_rect: tuple[int, int, int, int]
    source_size: tuple[int, int]
    dx: float
    dy: float
    visual_action: int
    model_action: int | float | None
    model_source: str | None
    model_samples: int | None
    model_kind: str | None = None
    model_note: str | None = None


def fixed_crop(frame, origin):
    """Crop exactly one Signal Catch canvas without expanding the request."""
    if getattr(frame, "size", None) is None:
        raise ValueError("No retained preview")
    if (not isinstance(origin, (tuple, list)) or len(origin) != 2
            or any(type(value) is not int for value in origin)):
        raise ValueError("Choose an integer crop origin")
    x, y = origin
    width, height = frame.size
    crop_width, crop_height = ANALYSIS_SIZE
    if x < 0 or y < 0 or x + crop_width > width or y + crop_height > height:
        raise ValueError("The full 480x300 crop must fit inside the retained preview")
    return frame.crop((x, y, x + crop_width, y + crop_height))


def apply_exclusion_masks(frame, masks):
    """Return a copied frame with every selected exclusion rectangle blacked out."""
    from PIL import Image, ImageDraw

    if not isinstance(frame, Image.Image):
        raise ValueError("A retained local image is required")
    width, height = frame.size
    if (width <= 0 or height <= 0 or width > 8192 or height > 8192
            or width * height > 16_000_000):
        raise ValueError("The selected image exceeds safe dimensions")
    if not isinstance(masks, (tuple, list)) or len(masks) > 64:
        raise ValueError("The exclusion mask list is invalid")
    validated = []
    for rect in masks:
        if (not isinstance(rect, (tuple, list)) or len(rect) != 4
                or any(type(value) is not int for value in rect)):
            raise ValueError("An exclusion mask has invalid bounds")
        left, top, right, bottom = rect
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("An exclusion mask is outside the selected image")
        validated.append((left, top, right, bottom))
    masked = frame.convert("RGBA" if "A" in frame.getbands() else "RGB")
    draw = ImageDraw.Draw(masked)
    for left, top, right, bottom in validated:
        fill = (0, 0, 0, 255) if masked.mode == "RGBA" else (0, 0, 0)
        draw.rectangle((left, top, right - 1, bottom - 1), fill=fill)
    return masked


def format_frame_change_summary(summary):
    """Format bounded local image-change statistics without storing image content."""
    if not getattr(summary, "baseline_available", False):
        return (
            f"Local baseline: none for this {summary.width}×{summary.height} selected image. "
            "The first reviewed frame becomes the in-memory comparison baseline."
        )
    lines = [
        f"Local masked-frame change: {summary.changed_ratio:.1%} of pixels changed; "
        f"mean channel difference {summary.mean_intensity:.3f} (0–1).",
    ]
    for region in sorted(summary.regions, key=lambda item: (-item.changed_ratio, item.row, item.column))[:8]:
        lines.append(
            f"Region row {region.row + 1}, column {region.column + 1} "
            f"({region.x0},{region.y0})–({region.x1},{region.y1}): "
            f"{region.changed_ratio:.1%} changed; mean {region.mean_intensity:.3f}."
        )
    if len(summary.regions) > 8:
        lines.append(f"{len(summary.regions) - 8} additional changed region(s) omitted from this summary.")
    return "\n".join(lines)


def format_package_preview(plan, *, maximum_rows=3):
    """Build a bounded, human-readable preview from the exact local package plan."""
    if type(maximum_rows) is not int or not 1 <= maximum_rows <= 5:
        raise ValueError("The preview row limit must be from one through five")
    try:
        manifest = plan.manifest
        entries = {entry.name: entry for entry in plan.entries}
        sample_entry = entries["samples.json"]
        payload = json.loads(sample_entry.content_preview)
        rows = payload.get("rows") if isinstance(payload, dict) else payload
        provenance = manifest["provenance"]
        evaluation = manifest["evaluation"]
    except (AttributeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise ValueError("The package preview is incomplete") from error
    if (type(plan.size_bytes) is not int or type(plan.sha256) is not str
            or not isinstance(rows, list) or type(manifest.get("count")) is not int):
        raise ValueError("The package preview is invalid")
    lines = [
        "Review the exact local ZIP snapshot below. Nothing is saved until you confirm.",
        f"Archive: {plan.size_bytes:,} bytes · SHA-256 {plan.sha256}",
    ]
    for name in ("manifest.json", "samples.json"):
        entry = entries.get(name)
        if entry is None:
            raise ValueError("The package preview is missing a required entry")
        lines.append(f"{name}: {entry.size_bytes:,} bytes · SHA-256 {entry.sha256}")
    lines.extend((
        f"Format: v{manifest.get('version')} · algorithm {manifest.get('algorithm')} · "
        f"{manifest['count']} demonstration row(s)",
        "Fields: elapsed_seconds, dx, dy, action. The package contains numeric demonstrations and "
        "local model data; it contains no screenshots, API keys, device identifiers, or operation log.",
        f"Recorded source category: {provenance.get('source_category', 'unknown')}; "
        f"export consent scope: {provenance.get('consent_scope', 'unknown')}.",
    ))
    if manifest.get("version") == 5:
        temporal = manifest.get("temporal", {})
        counts = manifest.get("sample_counts", {})
        if temporal.get("count", 0):
            lines.append(
                f"Opt-in temporal policy: {temporal.get('algorithm', 'unknown')} · "
                f"{temporal.get('count', 0)} sequential demonstration row(s). "
                "It is stored beside the PlayStyle model and is never selected automatically."
            )
        else:
            lines.append(
                "This v5 package preserves per-sample provenance but does not include a temporal policy."
            )
        lines.append(
            f"Examples: {counts.get('total', len(rows))} total · "
            f"{counts.get('other_sources', 0)} non-AI · "
            f"{counts.get('reviewed_ai_annotation', 0)} explicitly reviewed AI label(s)."
        )
        lines.append(
            "The chronological holdout below evaluates only the PlayStyle model; "
            "the temporal policy has not been separately evaluated in this package."
        )
    if evaluation.get("status") == "available":
        lines.append(
            ("Internal chronological PlayStyle holdout: " if manifest.get("version") == 5
             else "Internal chronological holdout: ") +
            f"{evaluation.get('train_count')} train / {evaluation.get('test_count')} test, "
            f"{evaluation.get('unknown_count')} unknown; MAE "
            f"{evaluation.get('mae_x10000', 'unreported')}/10000."
        )
    else:
        lines.append(
            ("Internal chronological PlayStyle holdout unavailable: "
             if manifest.get("version") == 5 else "Internal chronological holdout unavailable: ") +
            f"{evaluation.get('reason', 'reason not recorded')}."
        )
    lines.append(f"Sample preview (first {min(maximum_rows, len(rows))} row(s) only):")
    lines.extend(json.dumps(row, ensure_ascii=True, separators=(",", ":")) for row in rows[:maximum_rows])
    if len(rows) > maximum_rows:
        lines.append(f"{len(rows) - maximum_rows} remaining row(s) are not shown here.")
    lines.append("Inspect the selected values before sharing; ZIP exports are not encrypted.")
    return "\n".join(lines)


def preview_point(point, displayed_size, source_size):
    """Map a displayed preview click to its exact source pixel, rounding inward."""
    if (not isinstance(point, (tuple, list)) or len(point) != 2
            or any(type(value) is not int for value in point)):
        raise ValueError("Choose a preview point")
    if (len(displayed_size) != 2 or len(source_size) != 2
            or min(*displayed_size, *source_size) <= 0):
        raise ValueError("Invalid preview dimensions")
    x, y = point
    shown_width, shown_height = displayed_size
    source_width, source_height = source_size
    if not 0 <= x < shown_width or not 0 <= y < shown_height:
        raise ValueError("Choose a point inside the preview")
    # Nearest source pixel keeps common crop offsets reachable on thumbnails.
    return ((2 * x * source_width + shown_width) // (2 * shown_width),
            (2 * y * source_height + shown_height) // (2 * shown_height))


def load_local_learning_package(path):
    """Load one bounded ZIP package from a local drive; reject network paths."""
    candidate = os.fspath(path)
    if (not isinstance(candidate, str) or not candidate.strip()
            or candidate.startswith(("\\\\", "//"))
            or os.path.splitext(candidate)[1].lower() != ".zip"):
        raise ValueError("Choose a local Signal Catch ZIP package")
    if os.name == "nt":
        drive = os.path.splitdrive(os.path.abspath(candidate))[0]
        if not drive:
            raise ValueError("Choose a local drive path")
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        get_drive_type = kernel.GetDriveTypeW
        get_drive_type.argtypes = [wt.LPCWSTR]
        get_drive_type.restype = wt.UINT
        if get_drive_type(drive + "\\") == 4:  # DRIVE_REMOTE
            raise ValueError("Network locations are not supported")
    if __package__:
        from .learning_package import load_package
    else:
        from learning_package import load_package
    return load_package(candidate)


def confirmed_learning_candidate(current, candidate, confirmed):
    """Keep the current model object unless replacement was explicitly confirmed."""
    if type(confirmed) is not bool:
        raise ValueError("Replacement confirmation must be explicit")
    return candidate if confirmed else current


def accepted_label_not_added(had_frozen_model, trained):
    """Identify a failed update that preserved an existing frozen strategy."""
    if type(had_frozen_model) is not bool or type(trained) is not bool:
        raise ValueError("AI label outcome flags must be boolean")
    return had_frozen_model and not trained


def review_context_is_current(session, generation, original_inspection,
                              original_suggestion, original_observation,
                              original_frame, original_target,
                              current_inspection, current_observation,
                              current_frame, current_target):
    """Reject a review dialog result if scope or suggestion changed while it was open."""
    return (
        session.accepts_result(generation)
        and current_inspection is original_inspection
        and getattr(current_inspection, "suggestion", None) is original_suggestion
        and current_observation is original_observation
        and current_frame is original_frame
        and current_target == original_target
    )


def analyze_retained_scope(frame, api, target, source, source_rect, source_size,
                           model=None, model_source=None):
    """Analyze only a retained 480x300 crop, checking its source window twice."""
    if getattr(frame, "size", None) != ANALYSIS_SIZE:
        raise ValueError("Select an exact 480x300 crop before analysis")
    if (not isinstance(source_rect, (tuple, list)) or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)):
        raise ValueError("Invalid retained scope bounds")
    if (not isinstance(source_size, (tuple, list)) or len(source_size) != 2
            or any(type(value) is not int for value in source_size)):
        raise ValueError("Invalid source dimensions")
    left, top, right, bottom = source_rect
    if (left < 0 or top < 0 or right > source_size[0] or bottom > source_size[1]
            or (right - left, bottom - top) != ANALYSIS_SIZE):
        raise ValueError("The retained scope changed")
    if not isinstance(source, str) or not source:
        raise ValueError("Missing scope provenance")
    if target is not None and (api is None or api.identify(target.handle) != target):
        raise ValueError("Window changed. Select it again.")
    if model is not None:
        if not getattr(model, "ready", False) or not isinstance(model_source, str) or not model_source:
            raise ValueError("The local learning package is not ready")

    if __package__:
        from .visual_play import observe, choose_action
    else:
        from visual_play import observe, choose_action
    dx, dy = observe(frame)
    if target is not None and api.identify(target.handle) != target:
        raise ValueError("Window changed during analysis")
    visual_action = choose_action(dx)
    model_action = None
    model_kind = None
    model_note = None
    if model is not None:
        temporal_only = (callable(getattr(model, "observe", None))
                         and not callable(getattr(model, "predict", None)))
        if temporal_only:
            model_kind = "TemporalImitation"
            model_note = (
                "A single image cannot provide sequence history. This preview did not "
                "advance or reset the temporal model; action is unknown."
            )
        else:
            model_kind = "PlayStyle"
            predictor = getattr(model, "predict_supported", None)
            if not callable(predictor):
                predictor = model.predict
            model_action = predictor(dx, dy)
            if model_action is not None:
                if type(model_action) not in (int, float):
                    raise ValueError("The local model returned an invalid action")
                try:
                    numeric_action = float(model_action)
                except (OverflowError, ValueError) as error:
                    raise ValueError("The local model returned an invalid action") from error
                if not isfinite(numeric_action) or not -1 <= numeric_action <= 1:
                    raise ValueError("The local model returned an invalid action")
    return AnalysisResult(
        source=source,
        source_rect=tuple(source_rect),
        source_size=tuple(source_size),
        dx=dx,
        dy=dy,
        visual_action=visual_action,
        model_action=model_action,
        model_source=model_source,
        model_samples=getattr(model, "sample_count", None) if model is not None else None,
        model_kind=model_kind,
        model_note=model_note,
    )


class AnalysisSession:
    """Keep one result tied to the current retained preview generation."""

    def __init__(self):
        self._generation = 0
        self.result = None

    @property
    def generation(self):
        return self._generation

    def accepts_result(self, generation):
        """Return whether a result still belongs to the active scope generation."""
        return type(generation) is int and generation == self._generation

    def invalidate(self):
        self._generation += 1
        self.result = None

    def analyze(self, *args, **kwargs):
        self.result = None
        generation = self._generation
        result = analyze_retained_scope(*args, **kwargs)
        if generation != self._generation:
            raise ValueError("The retained scope changed during analysis")
        self.result = result
        return result


class OneShotSendGate:
    """Authorize one pending transport call; revocation never waits for network I/O."""

    def __init__(self):
        self._lock = Lock()
        self._generation = None

    def arm(self, generation):
        if type(generation) is not int or generation < 0:
            raise ValueError("Invalid AI request generation")
        with self._lock:
            self._generation = generation

    def revoke(self, generation=None):
        with self._lock:
            if generation is None or self._generation == generation:
                self._generation = None

    def authorize(self, generation):
        if type(generation) is not int or generation < 0:
            return False
        with self._lock:
            if self._generation != generation:
                return False
            self._generation = None
            return True


class TemporalPolicyAdapter:
    """Present the selected temporal model through the embedded play policy contract."""

    def __init__(self, model):
        self.model = model
        self.ready = True
        self.sample_count = len(model.to_dict()["samples"])
        self.strategy_name = "Temporal imitation"

    def observe(self, timestamp, dx, dy):
        return self.model.observe(timestamp, dx, dy)

    def reset(self):
        self.model.reset()


class UnavailableTemporalPolicy:
    """Fail closed when a temporal choice exists but no compatible model is loaded."""

    ready = False
    sample_count = 0
    strategy_name = "Temporal imitation (unavailable)"

    def observe(self, _timestamp, _dx, _dy):
        return None

    def reset(self):
        return None


def action_name(action):
    return {-1: "Left", 0: "Stay", 1: "Right"}.get(action, "No prediction")


def format_model_action(action):
    """Show discrete predictions or continuous direction and normalized strength."""
    if type(action) is int:
        return action_name(action) if action in (-1, 0, 1) else "Unknown"
    if type(action) is not float or not isfinite(action) or not -1 <= action <= 1:
        return "Unknown"
    direction = "Left" if action < 0 else "Right" if action > 0 else "Stay"
    return f"{direction} · strength {abs(action):.2f}"


def format_analysis(result):
    """Format observation and model provenance without implying live control."""
    left, top, right, bottom = result.source_rect
    lines = [
        f"Scope: {result.source}",
        (f"Source pixels: ({left}, {top})–({right}, {bottom}) of "
         f"{result.source_size[0]}×{result.source_size[1]}; retained image 480×300."),
        f"Pixel observation: dx={result.dx:.1f}, dy={result.dy:.1f}",
        f"Visual rule (choose_action): {action_name(result.visual_action)}",
    ]
    if result.model_source is None:
        lines.append("Local model prediction: no local model loaded.")
    else:
        model_kind = result.model_kind or "Local model"
        lines.append(f"{model_kind} prediction: {format_model_action(result.model_action)}.")
        lines.append(f"Model source: {result.model_source} ({result.model_samples} samples).")
    if result.model_note:
        lines.append(result.model_note)
    lines.append("Source: this retained image only; no game state or input automation.")
    return "\n".join(lines)


@dataclass(frozen=True)
class Target:
    handle: int
    pid: int
    thread: int
    title: str
    kind: str
    size: tuple[int, int]


def selection(start, end, preview, source):
    """Map a reverse or forward drag inward to whole, authorized source pixels."""
    result = []
    for a, b, shown, actual in zip(start, end, preview, source, strict=True):
        if min(shown, actual) <= 0:
            raise ValueError("Invalid dimensions")
        low, high = sorted((a, b))
        first = (max(0, low) * actual + shown - 1) // shown
        last = min(high, shown) * actual // shown
        if first >= last:
            raise ValueError("Drag a larger rectangle")
        result.append((first, last))
    (x, right), (y, bottom) = result
    return x, y, right, bottom


def selection_outward(start, end, preview, source):
    """Map a drag to every source pixel it touches, for privacy redaction only."""
    if (len(start) != 2 or len(end) != 2 or len(preview) != 2 or len(source) != 2
            or any(type(value) is not int for value in (*start, *end, *preview, *source))):
        raise ValueError("Mask selection coordinates must be integers")
    result = []
    for a, b, shown, actual in zip(start, end, preview, source, strict=True):
        if shown <= 0 or actual <= 0:
            raise ValueError("Invalid mask dimensions")
        low = max(0, min(shown, min(a, b)))
        high = max(0, min(shown, max(a, b)))
        if low >= high:
            raise ValueError("Drag a non-empty rectangle to mask")
        first = low * actual // shown
        last = (high * actual + shown - 1) // shown
        first = max(0, min(actual, first))
        last = max(0, min(actual, last))
        if first >= last:
            raise ValueError("Drag a non-empty rectangle to mask")
        result.append((first, last))
    (x, right), (y, bottom) = result
    return x, y, right, bottom


class ScopeCheckLoop:
    """Keep one cancellable foreground-scope check scheduled at a time."""

    def __init__(self, after, after_cancel, is_active, callback, interval_ms=250):
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError("The scope check interval must be a positive integer")
        self._after = after
        self._after_cancel = after_cancel
        self._is_active = is_active
        self._callback = callback
        self._interval_ms = interval_ms
        self._timer = None
        self._enabled = False

    @property
    def pending(self):
        return self._timer is not None

    def start(self):
        self._enabled = True
        self._schedule()

    def stop(self):
        self._enabled = False
        timer = self._timer
        self._timer = None
        if timer is not None:
            try:
                self._after_cancel(timer)
            except Exception:
                pass

    def _schedule(self):
        if self._enabled and self._timer is None and self._is_active():
            self._timer = self._after(self._interval_ms, self._run)

    def _run(self):
        self._timer = None
        if not self._enabled or not self._is_active():
            return
        try:
            self._callback()
        finally:
            self._schedule()


class Windows:
    """Render only the authorized HWND into a bounded memory bitmap."""

    def __init__(self):
        user = ct.WinDLL("user32", use_last_error=True)
        gdi = ct.WinDLL("gdi32", use_last_error=True)
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        handle, integer, ptr = wt.HANDLE, ct.c_int, ct.c_void_p

        def bind(lib, name, result, *args):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args
            setattr(self, name, fn)

        bind(user, "EnumWindows", wt.BOOL, self.callback, wt.LPARAM)
        bind(user, "GetForegroundWindow", handle)
        for name in ("IsWindowVisible", "IsIconic", "IsHungAppWindow"):
            bind(user, name, wt.BOOL, handle)
        for name in ("GetShellWindow", "GetDesktopWindow"):
            bind(user, name, handle)
        for name in ("GetWindowTextW", "GetClassNameW"):
            bind(user, name, integer, handle, wt.LPWSTR, integer)
        bind(user, "GetWindowThreadProcessId", wt.DWORD, handle, ct.POINTER(wt.DWORD))
        bind(user, "GetClientRect", wt.BOOL, handle, ct.POINTER(wt.RECT))
        bind(user, "PrintWindow", wt.BOOL, handle, handle, wt.UINT)
        bind(gdi, "CreateCompatibleDC", handle, handle)
        bind(gdi, "CreateDIBSection", handle, handle, ptr, wt.UINT, ptr, handle, wt.DWORD)
        bind(gdi, "SelectObject", handle, handle, handle)
        bind(gdi, "DeleteObject", wt.BOOL, handle)
        bind(gdi, "DeleteDC", wt.BOOL, handle)
        bind(gdi, "GdiFlush", wt.BOOL)

    def foreground_pid(self):
        hwnd = self.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wt.DWORD()
        self.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value

    def identify(self, hwnd):
        if not hwnd or hwnd in (self.GetDesktopWindow(), self.GetShellWindow()):
            return None
        if not self.IsWindowVisible(hwnd) or self.IsIconic(hwnd) or self.IsHungAppWindow(hwnd):
            return None
        pid, rect = wt.DWORD(), wt.RECT()
        thread = self.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        if not thread or pid.value in (0, os.getpid()) or not self.GetClientRect(hwnd, ct.byref(rect)):
            return None
        name, kind = ct.create_unicode_buffer(512), ct.create_unicode_buffer(256)
        if not 0 < self.GetWindowTextW(hwnd, name, len(name)) < len(name) - 1:
            return None
        if not self.GetClassNameW(hwnd, kind, len(kind)) or kind.value in (
                "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return None
        if min(rect.right, rect.bottom) <= 0 or rect.right * rect.bottom > 16_777_216:
            return None
        return Target(hwnd, pid.value, thread, name.value, kind.value, (rect.right, rect.bottom))

    def targets(self):
        found = []

        @self.callback
        def collect(hwnd, unused):
            item = self.identify(hwnd)
            if item:
                found.append(item)
            return True

        if not self.EnumWindows(collect, 0):
            raise OSError("Window enumeration failed")
        return found

    def render(self, hwnd, size):
        from PIL import Image
        import struct

        w, h = size
        header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        dc = self.CreateCompatibleDC(None)
        if not dc:
            raise OSError("Cannot allocate capture surface")
        bitmap = old = None
        try:
            pixels = ct.c_void_p()
            bitmap = self.CreateDIBSection(dc, header, 0, ct.byref(pixels), None, 0)
            if not bitmap or not pixels.value:
                raise OSError("Cannot allocate bitmap")
            old = self.SelectObject(dc, bitmap)
            if not old or old == ct.c_void_p(-1).value:
                raise OSError("Cannot select bitmap")
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT. Never fall back to desktop capture.
            if not self.PrintWindow(hwnd, dc, 3) or not self.GdiFlush():
                raise OSError("This window does not support preview")
            return Image.frombytes("RGB", size, ct.string_at(pixels, w * h * 4), "raw", "BGRX")
        finally:
            if old:
                self.SelectObject(dc, old)
            self.DeleteDC(dc)
            if bitmap:
                self.DeleteObject(bitmap)


def snapshot(api, target):
    """A fresh button press authorizes exactly one client-area preview."""
    if not target or not target.handle or api.identify(target.handle) != target:
        raise ValueError("Window changed. Select it again.")
    frame = api.render(target.handle, target.size)
    try:
        if api.identify(target.handle) != target or frame.size != target.size:
            raise ValueError("Window changed during capture")
    except Exception:
        frame.close()
        raise
    return frame


def monitor_snapshot(api, target, source_rect=None):
    """Capture only the authorized window, optionally retaining its authorized crop."""
    frame = snapshot(api, target)
    if source_rect is None or source_rect == (0, 0, *target.size):
        return frame
    try:
        if (not isinstance(source_rect, (tuple, list)) or len(source_rect) != 4
                or any(type(value) is not int for value in source_rect)):
            raise ValueError("Invalid selected-window crop")
        left, top, right, bottom = source_rect
        width, height = target.size
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("Selected-window crop is outside the authorized client area")
        cropped = frame.crop(tuple(source_rect))
    except Exception:
        frame.close()
        raise
    frame.close()
    return cropped


def capture_masked_monitor_snapshot(api, target, source_rect, masks):
    """Capture one authorized region and apply the bound masks before queueing it."""
    captured = monitor_snapshot(api, target, source_rect)
    if not masks:
        return captured
    try:
        return apply_exclusion_masks(captured, masks)
    finally:
        captured.close()


def focus_was_lost(application_pid, foreground_pid):
    """Fail closed when another process owns the foreground window."""
    return foreground_pid != application_pid


def foreground_application_is_current(api, application_pid=None):
    """Return whether the running application still owns the foreground window."""
    if application_pid is None:
        application_pid = os.getpid()
    if type(application_pid) is not int or application_pid <= 0:
        return False
    try:
        foreground_pid = api.foreground_pid()
        if type(foreground_pid) is not int or foreground_pid <= 0:
            return False
        return foreground_pid == application_pid
    except Exception:
        return False


def foreground_scope_is_current(api, target, application_pid=None):
    """Return whether the app is foreground and its selected window is unchanged."""
    return (
        target is not None
        and foreground_application_is_current(api, application_pid)
        and api_target_is_current(api, target)
    )


def api_target_is_current(api, target):
    """Check one selected window identity without trusting cached handles."""
    try:
        return target is not None and api.identify(target.handle) == target
    except Exception:
        return False


def authorized_source_is_current(api, target, source_label, application_pid=None):
    """Allow either one selected window or the explicitly selected single display crop."""
    if target is not None:
        return foreground_scope_is_current(api, target, application_pid)
    return (
        source_label == "Primary display selection"
        and foreground_application_is_current(api, application_pid)
    )


def authorized_monitor_snapshot(api, target, source_rect, masks, application_pid=None):
    """Capture only while foreground and target identity checks succeed before and after."""
    if target is None or not foreground_scope_is_current(api, target, application_pid):
        raise PermissionError("Foreground or selected-window authorization could not be verified")
    image = capture_masked_monitor_snapshot(api, target, source_rect, masks)
    try:
        if not foreground_scope_is_current(api, target, application_pid):
            raise PermissionError("Foreground or selected-window authorization changed during capture")
    except Exception:
        image.close()
        raise
    return image


def preview_delivery_is_current(api, target, token, current_generation, running,
                                application_pid=None):
    """Reject stale preview entries and require foreground ownership at UI delivery."""
    return (
        type(token) is int and token == current_generation and running is True
        and target is not None
        and foreground_scope_is_current(api, target, application_pid)
    )


def authorize_ai_transport(gate, token, api, target, source_label=None, application_pid=None):
    """Consume one request token only while the selected app scope remains authorized."""
    if not authorized_source_is_current(api, target, source_label, application_pid):
        gate.revoke(token)
        return False
    if not gate.authorize(token):
        return False
    if not authorized_source_is_current(api, target, source_label, application_pid):
        gate.revoke(token)
        return False
    return True


def ai_result_scope_is_current(session, token, api, request_target, current_target,
                               request_source, current_source, current_frame, request_frame,
                               current_rect, request_rect, current_source_size,
                               request_source_size, current_masks, request_masks,
                               current_config, request_config, application_pid=None):
    """Require the same explicitly authorized source, frame, and configuration."""
    return (
        session.accepts_result(token)
        and current_target == request_target
        and request_source == current_source
        and (request_target is not None or request_source == "Primary display selection")
        and current_frame is request_frame
        and current_rect == request_rect
        and current_source_size == request_source_size
        and tuple(current_masks) == tuple(request_masks)
        and current_config is request_config
        and authorized_source_is_current(api, request_target, request_source, application_pid)
    )


def confirmed_package_replacement(current, candidate, confirmed, clear_scope):
    """Clear the old authorized scope only when a replacement package is confirmed."""
    replacement = confirmed_learning_candidate(current, candidate, confirmed)
    if replacement is current:
        return current
    clear_scope()
    return replacement


def publish_preview_entry(results, lock, entry, stop_event, generation_getter):
    """Publish one preview only if its worker still owns the active generation."""
    with lock:
        try:
            current_generation = generation_getter()
        except Exception:
            current_generation = None
        if stop_event.is_set() or entry[0] != current_generation:
            if entry[1] is not None:
                entry[1].close()
            return False
        while True:
            try:
                _old_token, image, _timestamp, _error = results.get_nowait()
            except Empty:
                break
            if image is not None:
                image.close()
        try:
            results.put_nowait(entry)
        except Exception:
            if entry[1] is not None:
                entry[1].close()
            return False
        return True


def publish_preview_failure(results, lock, token, stop_event, reason, generation_getter):
    """Publish only the current worker's failure; stale workers cannot revoke newer state."""
    with lock:
        try:
            current_generation = generation_getter()
        except Exception:
            current_generation = None
        if stop_event.is_set() or token != current_generation:
            return False
        stop_event.set()
        while True:
            try:
                _old_token, image, _timestamp, _error = results.get_nowait()
            except Empty:
                break
            if image is not None:
                image.close()
        try:
            results.put_nowait((token, None, None, reason))
        except Exception:
            return False
        return True


def format_ai_result(result, frame_timestamp=None):
    """Format all returned visual text and events without implying image data in text-only mode."""
    lines = [f"Source frame captured around {frame_timestamp or 'unknown local time'}."]
    modality = getattr(result, "modality", "vision")
    visual = modality in ("vision", "scope_reading")
    if modality == "scope_reading":
        lines.append(
            "Read-only general image interpretation. It may miss, misread, or omit visible information; "
            "no action suggestion was requested or applied."
        )
    elif modality == "text":
        lines.append(
            "Text-only numeric review: no image was sent. OCR, visible text, and UI-event "
            "recognition were not requested or performed."
        )
    elif not visual:
        lines.append("Unknown response mode. No image interpretation is available.")

    if visual:
        rows = tuple(getattr(result, "text", ()) or ())
        if rows:
            lines.append("OCR / visible text:")
            for row in rows:
                value = f" = {row.value}" if row.value is not None else ""
                bounds = f" @ {row.bounds}" if row.bounds is not None else ""
                lines.append(f"• {row.text} [{row.language}, {row.confidence:.2f}]{value}{bounds}")
        else:
            lines.append("OCR / visible text: no text returned.")
        events = tuple(getattr(result, "events", ()) or ())
        if events:
            for event in events:
                lines.append(
                    f"UI event #{event.order + 1}: {event.name} — {event.meaning} "
                    f"({event.confidence:.2f}, {event.bounds})"
                )
        else:
            lines.append("UI events: none returned.")

    suggestion = getattr(result, "suggestion", None) if modality != "scope_reading" else None
    if modality == "text":
        if suggestion is None:
            lines.append("Numeric action suggestion: none.")
        elif suggestion.action is None:
            lines.append(f"Numeric action suggestion: unknown ({suggestion.confidence:.2f}).")
        else:
            lines.append(
                f"Numeric action suggestion: {suggestion.action.title()} "
                f"({suggestion.confidence:.2f}) — {suggestion.reason}"
            )
    elif visual and modality != "scope_reading":
        if suggestion is None:
            lines.append("Action suggestion: none.")
        elif suggestion.action is None:
            lines.append(f"Action suggestion: unknown ({suggestion.confidence:.2f}).")
        else:
            lines.append(
                f"Action suggestion: {suggestion.action.title()} "
                f"({suggestion.confidence:.2f}) — {suggestion.reason}"
            )
        lines.append("No suggested action was executed. Review or reject it below.")
    return "\n".join(lines)


def replace_text_contents(widget, text):
    """Replace a read-only text widget's complete content and leave it non-editable."""
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    if text:
        widget.insert("1.0", text)
    widget.configure(state="disabled")


def save_monitor_log(path, entries, reviews):
    """Save bounded status events and reviewed AI decisions to a new local JSON file."""
    if (not isinstance(entries, (tuple, list)) or len(entries) > 200
            or any(not isinstance(item, str) or len(item) > 2000 for item in entries)):
        raise ValueError("Invalid monitor log entries")
    if not isinstance(reviews, (tuple, list)) or len(reviews) > 64:
        raise ValueError("Invalid AI review history")
    decisions = []
    for row in reviews:
        decisions.append({
            "action": row.action,
            "accepted": row.accepted,
            "training_label_added": row.training_label_added,
            "reason": row.reason,
            "suggestion_reason": row.suggestion_reason,
            "confidence": row.confidence,
            "provider_mode": row.provider_mode,
            "provider": row.provider,
            "model": row.model,
        })
    payload = json.dumps({
        "schema": "shadowplayer-monitor-log/1",
        "signature": "OpenAI-Codex",
        "events": list(entries),
        "ai_reviews": decisions,
    }, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    target = Path(path)
    temporary = NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(stage, target)
        else:
            os.link(stage, target)
        stage = None
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def app_preferences_path(local_app_data=None):
    """Return the per-user preferences path without creating it."""
    base = local_app_data if local_app_data is not None else os.environ.get("LOCALAPPDATA")
    if not isinstance(base, str) or not base.strip():
        return None
    candidate = Path(base)
    if not candidate.is_absolute() or str(candidate).startswith(("\\\\", "//")):
        return None
    return candidate / "ShadowPlayer" / "app-preferences.json"


def _valid_recent_projects(value):
    if not isinstance(value, list):
        return []
    accepted = []
    for row in value[:10]:
        if not isinstance(row, dict):
            continue
        path = row.get("path")
        count = row.get("sample_count")
        updated_at = row.get("updated_at")
        if (not isinstance(path, str) or len(path) > 2048 or path.startswith(("\\\\", "//"))
                or not Path(path).is_absolute() or Path(path).suffix.lower() != ".zip"
                or type(count) is not int or not 0 <= count <= 2048
                or not isinstance(updated_at, str) or len(updated_at) > 64):
            continue
        accepted.append({
            "path": path,
            "name": Path(path).name[:128],
            "sample_count": count,
            "updated_at": updated_at,
        })
    return accepted


def load_app_preferences(path):
    """Load only preferences that were previously saved with explicit consent."""
    defaults = {"storage_consent": False, "sidebar_mode": "quick_links", "recent_projects": []}
    if path is None:
        return defaults
    try:
        payload = Path(path).read_bytes()
        if len(payload) > 16 * 1024:
            return defaults
        document = json.loads(payload.decode("utf-8"))
        if (not isinstance(document, dict) or document.get("schema") != APP_PREFERENCE_SCHEMA
                or document.get("storage_consent") is not True
                or document.get("sidebar_mode") not in HOME_PANEL_MODES):
            return defaults
        return {
            "storage_consent": True,
            "sidebar_mode": document["sidebar_mode"],
            "recent_projects": _valid_recent_projects(document.get("recent_projects", [])),
        }
    except (OSError, UnicodeError, ValueError, TypeError):
        return defaults


def save_app_preferences(path, sidebar_mode, storage_consent, recent_projects=()):
    """Save local sidebar preferences only after the user selects storage consent."""
    if sidebar_mode not in HOME_PANEL_MODES or type(storage_consent) is not bool:
        raise ValueError("Invalid app preference")
    if path is None:
        return False
    document = {"schema": APP_PREFERENCE_SCHEMA, "storage_consent": storage_consent}
    if storage_consent:
        document["sidebar_mode"] = sidebar_mode
        document["recent_projects"] = _valid_recent_projects(list(recent_projects))
    encoded = json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stage, target)
        stage = None
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)
    return True


def main(argv=None):
    startup_options = parse_startup_options(argv)
    ui_test_screen2 = startup_options.ui_test_screen2
    if sys.platform != "win32":
        raise SystemExit("Scope preview requires Windows")
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog, filedialog
    from tkinter import font as tkfont
    from PIL import ImageTk, Image
    if __package__:
        from .ai_assist import (
            MultimodalClient, ProviderConfig, ProviderError, ReviewLedger,
            PROVIDER_LABELS, add_accepted_action_label, payload_preview, provider_defaults,
        )
        from .play_style import PlayStyle
        from .learning_package import (
            SOURCE_CATEGORIES, prepare_package_preview, save_package_preview,
        )
        from .learning_review import (
            aggregate_source_categories, append_reviewed_ai_example,
            can_append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
        )
        from .temporal_imitation import TemporalImitation
        from .scope_reading import prepare_masked_png, summarize_frame_changes
        from .human_input import format_quality_summary
        from .learning_workspace_ui import LearningWorkspacePanel
        from .visual_play import main as create_embedded_play
        from .privacy_notice import (
            LEGAL_LINKS, NOTICE_LAST_UPDATED, NOTICE_VERSION, complete_notice_decision,
            invalidate_notice_decision, notice_acceptance_path, notice_dialog_geometry,
            notice_is_current, scaled_font_size,
        )
        from .privacy_notice_ui import (
            build_settings_data_summary, open_about_dialog, run_startup_notice,
        )
    else:
        from ai_assist import (
            MultimodalClient, ProviderConfig, ProviderError, ReviewLedger,
            PROVIDER_LABELS, add_accepted_action_label, payload_preview, provider_defaults,
        )
        from play_style import PlayStyle
        from learning_package import (
            SOURCE_CATEGORIES, prepare_package_preview, save_package_preview,
        )
        from learning_review import (
            aggregate_source_categories, append_reviewed_ai_example,
            can_append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
        )
        from temporal_imitation import TemporalImitation
        from scope_reading import prepare_masked_png, summarize_frame_changes
        from human_input import format_quality_summary
        from learning_workspace_ui import LearningWorkspacePanel
        from visual_play import main as create_embedded_play
        from privacy_notice import (
            LEGAL_LINKS, NOTICE_LAST_UPDATED, NOTICE_VERSION, complete_notice_decision,
            invalidate_notice_decision, notice_acceptance_path, notice_dialog_geometry,
            notice_is_current, scaled_font_size,
        )
        from privacy_notice_ui import (
            build_settings_data_summary, open_about_dialog, run_startup_notice,
        )

    notice_path = notice_acceptance_path()
    notice_storage_warning = False
    if not notice_is_current(notice_path):
        accepted, remember_notice = run_startup_notice(tk, ttk, webbrowser.open)
        if not accepted:
            return 0
        decision = complete_notice_decision(notice_path, True, remember_notice)
        notice_storage_warning = remember_notice and not decision.persistence_succeeded

    user = ct.WinDLL("user32")
    dpi = getattr(user, "SetThreadDpiAwarenessContext", None)
    region_enabled = bool(dpi and dpi(ct.c_void_p(-4)))
    api = Windows()
    root = tk.Tk()
    if ui_test_screen2:
        root.withdraw()
    window_title, window_geometry = window_presentation(ui_test_screen2)
    root.title(window_title)
    root.geometry(window_geometry)
    root.minsize(1180, 760)
    root.configure(background="#000000")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Shell.TFrame", background="#000000")
    style.configure("Panel.TFrame", background="#0D0D0D")
    style.configure("Raised.TFrame", background="#111516")
    style.configure("TLabel", background="#0D0D0D", foreground="#A3B4B7")
    style.configure("Title.TLabel", background="#0D0D0D", foreground="#FFFFFF",
                    font=("Segoe UI", 17, "bold"))
    style.configure("Section.TLabel", background="#0D0D0D", foreground="#FFFFFF",
                    font=("Segoe UI", 10, "bold"))
    style.configure("Muted.TLabel", background="#0D0D0D", foreground="#A3B4B7")
    style.configure("TButton", background="#111516", foreground="#FFFFFF", padding=(9, 6))
    style.map("TButton", background=[("active", "#315778"), ("disabled", "#111516")],
              foreground=[("disabled", "#78888B")])
    style.configure("Accent.TButton", background="#005F67", foreground="#FFFFFF",
                    padding=(11, 7), font=("Segoe UI", 9, "bold"))
    style.map("Accent.TButton", background=[("active", "#08727A"), ("disabled", "#111516")],
              foreground=[("disabled", "#78888B")])
    style.configure("TCheckbutton", background="#0D0D0D", foreground="#C6D3DF")
    style.map("TCheckbutton", background=[("active", "#0D0D0D")])

    icon_dir = Path(__file__).resolve().parent / "assets"
    icon_png = icon_dir / "shadowplayer-app-icon.png"
    icon_ico = icon_dir / "shadowplayer-app-icon.ico"
    try:
        root.iconbitmap(str(icon_ico))
    except tk.TclError:
        pass
    home_icon_photo = None
    try:
        with Image.open(icon_png) as icon_image:
            icon_image = icon_image.convert("RGBA")
            icon_image.thumbnail((46, 46), Image.Resampling.LANCZOS)
            home_icon_photo = ImageTk.PhotoImage(icon_image)
    except (OSError, ValueError):
        pass

    preferences_file = None if ui_test_screen2 else app_preferences_path()
    saved_preferences = load_app_preferences(preferences_file)
    home_panel_mode = tk.StringVar(value=saved_preferences["sidebar_mode"])
    home_storage_consent = tk.BooleanVar(value=saved_preferences["storage_consent"])
    recent_learning_projects = [
        entry for entry in saved_preferences["recent_projects"] if Path(entry["path"]).is_file()
    ]
    active_page = None

    app_shell = ttk.Frame(root, style="Shell.TFrame")
    app_shell.pack(fill="both", expand=True)
    app_shell.columnconfigure(0, weight=0, minsize=220)
    app_shell.columnconfigure(1, weight=1)
    app_shell.rowconfigure(0, weight=1)
    app_sidebar = ttk.Frame(app_shell, style="Panel.TFrame", padding=12)
    app_sidebar.grid(row=0, column=0, sticky="nsew", padx=(10, 6), pady=10)

    app_brand = ttk.Frame(app_sidebar, style="Panel.TFrame")
    app_brand.pack(fill="x", pady=(0, 6))
    if home_icon_photo is not None:
        ttk.Label(app_brand, image=home_icon_photo).pack(side="left", padx=(0, 8))
    ttk.Label(app_brand, text="SHADOWPLAYER", style="Section.TLabel").pack(side="left", anchor="center")
    profile_button = ttk.Button(
        app_sidebar, text="KingsleyHK0323  ↗",
        command=lambda: open_external("https://github.com/KingsleyHK0323"),
    )
    profile_button.pack(fill="x", pady=(0, 20))
    ttk.Label(app_sidebar, text="PAGES", style="Muted.TLabel").pack(anchor="w", pady=(0, 5))
    app_nav_buttons = {}
    for page, label in APP_PAGE_LABELS.items():
        button = ttk.Button(
            app_sidebar, text=label, style="TButton",
            command=lambda selected=page: show_page(selected),
        )
        button.pack(fill="x", pady=2)
        app_nav_buttons[page] = button
    app_settings_button = ttk.Button(
        app_sidebar, text="Settings", command=lambda: open_settings(),
    )
    app_settings_button.pack(side="bottom", fill="x", pady=(8, 0))

    page_host = ttk.Frame(app_shell, style="Shell.TFrame")
    page_host.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
    page_host.rowconfigure(0, weight=1)
    page_host.columnconfigure(0, weight=1)
    home_page = ttk.Frame(page_host, style="Shell.TFrame")
    monitor_page = ttk.Frame(page_host, style="Shell.TFrame")
    teach_page = ttk.Frame(page_host, style="Shell.TFrame")
    imitate_page = ttk.Frame(page_host, style="Shell.TFrame")
    ai_page = ttk.Frame(page_host, style="Shell.TFrame")
    learning_page = ttk.Frame(page_host, style="Shell.TFrame")
    page_frames = {
        "home": home_page, "monitor": monitor_page, "teach": teach_page,
        "imitate": imitate_page, "ai_assist": ai_page, "learning_data": learning_page,
    }
    for page_frame in page_frames.values():
        page_frame.grid(row=0, column=0, sticky="nsew")

    feature_page_content = {}
    for page, title, subtitle in (
        ("teach", "Teach · Signal Catch", "Learn only from actions delivered to the in-app practice canvas."),
        ("imitate", "Imitate · Signal Catch", "Use the local demonstration model in the in-app practice canvas."),
        ("ai_assist", "AI assist", "Review one explicitly authorized scope; suggestions never control a game."),
        ("learning_data", "Learning data", "Manage the local Signal Catch demonstration and combined model ZIP."),
    ):
        shell = ttk.Frame(page_frames[page], style="Shell.TFrame", padding=18)
        shell.pack(fill="both", expand=True)
        header = ttk.Frame(shell, style="Panel.TFrame", padding=12)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text=subtitle, style="Muted.TLabel").pack(anchor="w", pady=(3, 0))
        content = ttk.Frame(shell, style="Panel.TFrame", padding=14)
        content.pack(fill="both", expand=True)
        feature_page_content[page] = content

    home_shell = ttk.Frame(home_page, style="Shell.TFrame")
    home_shell.pack(fill="both", expand=True, padx=10, pady=10)
    home_shell.columnconfigure(0, weight=72, minsize=660)
    home_shell.columnconfigure(1, weight=28, minsize=290)
    home_shell.rowconfigure(0, weight=1)
    home_center = ttk.Frame(home_shell, style="Panel.TFrame", padding=12)
    home_right = ttk.Frame(home_shell, style="Panel.TFrame", padding=12)
    home_center.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
    home_right.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))

    home_center.columnconfigure(0, weight=0, minsize=160)
    home_center.columnconfigure(1, weight=1)
    home_center.rowconfigure(1, weight=1)
    home_header = ttk.Frame(home_center, style="Panel.TFrame")
    home_header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
    ttk.Label(home_header, text="Home", style="Title.TLabel").pack(side="left", anchor="w")
    ttk.Label(home_header, text="Project overview and local previews",
              style="Muted.TLabel").pack(side="left", padx=(12, 0), anchor="center")
    home_subnav = ttk.Frame(home_center, style="Raised.TFrame", padding=8)
    home_subnav.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
    ttk.Label(home_subnav, text="Home", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
    home_section_heading = tk.StringVar(value="Welcome to ShadowPlayer")
    home_section_copy = tk.StringVar(value="")
    home_section_buttons = {}
    for section, label in HOME_SECTION_LABELS:
        button = ttk.Button(
            home_subnav, text=label,
            command=lambda selected=section: show_home_section(selected),
        )
        button.pack(fill="x", pady=2)
        home_section_buttons[section] = button
    home_body = ttk.Frame(home_center, style="Panel.TFrame", padding=18)
    home_body.grid(row=1, column=1, sticky="nsew")
    home_body.columnconfigure(0, weight=1)
    ttk.Label(home_body, textvariable=home_section_heading, style="Title.TLabel",
              wraplength=650).pack(anchor="w", pady=(2, 12))
    ttk.Label(home_body, textvariable=home_section_copy, wraplength=680,
              justify="left").pack(anchor="w", pady=(0, 20))
    home_monitor_button = ttk.Button(
        home_body, text="Open Game Monitor", style="Accent.TButton",
        command=lambda: show_page("monitor"),
    )
    home_monitor_button.pack(anchor="w", pady=(0, 20))
    home_capability_card = ttk.Frame(home_body, style="Raised.TFrame", padding=12)
    home_capability_card.pack(fill="x", pady=4)
    ttk.Label(home_capability_card, text="SELECTED-WINDOW PREVIEW", style="Section.TLabel").pack(anchor="w")
    ttk.Label(home_capability_card,
              text="Authorize one window before preview. Focus loss stops capture; no external input is sent.",
              wraplength=650, justify="left").pack(anchor="w", pady=(4, 0))
    home_learning_card = ttk.Frame(home_body, style="Raised.TFrame", padding=12)
    home_learning_card.pack(fill="x", pady=4)
    ttk.Label(home_learning_card, text="LEARNING AND AI", style="Section.TLabel").pack(anchor="w")
    ttk.Label(home_learning_card,
              text="Signal Catch examples and per-request AI review are available in the local preview. External-game training and AI takeover are unavailable.",
              wraplength=650, justify="left").pack(anchor="w", pady=(4, 0))
    home_feedback = tk.StringVar(value="Local app preview · no account or cloud connection required to open Home.")
    if notice_storage_warning:
        home_feedback.set(
            "Notice accepted for this session, but the device decision could not be saved. "
            "The notice will appear again next time."
        )
    ttk.Label(home_center, textvariable=home_feedback, wraplength=760,
              justify="left").grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    ttk.Button(home_right, text="Check update  ↗", command=lambda: open_external(
        "https://github.com/KingsleyHK0323/ShadowPlayer"
    )).pack(fill="x", pady=(0, 6))
    ttk.Button(home_right, text="Star it on GitHub  ↗", command=lambda: open_external(
        "https://github.com/KingsleyHK0323/ShadowPlayer"
    )).pack(fill="x", pady=6)
    ttk.Label(home_right, text="Both buttons open the repository. No update is installed and no star is added automatically.",
              wraplength=260, justify="left").pack(anchor="w", pady=(0, 12))
    ttk.Separator(home_right).pack(fill="x", pady=5)
    home_quick_links = ttk.Frame(home_right, style="Panel.TFrame")
    home_recent_projects = ttk.Frame(home_right, style="Panel.TFrame")
    ttk.Label(home_quick_links, text="QUICK LINKS", style="Section.TLabel").pack(anchor="w", pady=(3, 8))
    for label, url in (
        ("User guide  ↗", "https://kingsleyhk0323.github.io/ShadowPlayer/usage-guide.html"),
        ("Discord  ↗", "https://discord.gg/aaUQVJeCgC"),
        ("Report an issue  ↗", "https://github.com/KingsleyHK0323/ShadowPlayer/issues"),
    ):
        ttk.Button(home_quick_links, text=label, command=lambda address=url: open_external(address)).pack(fill="x", pady=3)
    ttk.Label(home_recent_projects, text="RECENT LEARNING PROJECTS", style="Section.TLabel").pack(anchor="w", pady=(3, 8))
    recent_empty_state = ttk.Label(
        home_recent_projects,
        text="No recent learning projects yet. Load or export a local learning ZIP from Game Monitor to add one.",
        wraplength=260, justify="left",
    )
    recent_empty_state.pack(anchor="w")
    recent_project_list = ttk.Frame(home_recent_projects, style="Panel.TFrame")
    recent_project_list.pack(fill="x", pady=(8, 0))
    home_panel_mode.trace_add("write", lambda *_args: show_home_panel())

    home_footer = ttk.Frame(home_shell, style="Panel.TFrame", padding=(12, 8))
    home_footer.grid(row=1, column=0, columnspan=2, sticky="ew")
    ttk.Label(home_footer, text="Terms and policies", style="Section.TLabel").pack(side="left", padx=(0, 10))
    for label, url in LEGAL_LINKS:
        ttk.Button(
            home_footer, text=label,
            command=lambda address=url: open_external(address),
        ).pack(side="left", padx=2)

    outer = ttk.Frame(monitor_page, style="Shell.TFrame")
    outer.pack(fill="both", expand=True, padx=10, pady=(10, 0))
    outer.columnconfigure(0, weight=15, minsize=220)
    outer.columnconfigure(1, weight=62, minsize=660)
    outer.columnconfigure(2, weight=23, minsize=290)
    outer.rowconfigure(0, weight=1)
    left = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    center = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    right = ttk.Frame(outer, style="Panel.TFrame", padding=12)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
    center.grid(row=0, column=1, sticky="nsew", padx=6, pady=(0, 8))
    right.grid(row=0, column=2, sticky="nsew", padx=(6, 0), pady=(0, 8))

    target_panel = ttk.Frame(left, style="Panel.TFrame")
    target_panel.pack(fill="x")
    ttk.Label(target_panel, text="AUTHORIZED WINDOW", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
    picker = ttk.Combobox(target_panel, state="readonly", width=26)
    picker.pack(fill="x", pady=(0, 7))
    target_buttons = ttk.Frame(target_panel, style="Panel.TFrame")
    target_buttons.pack(fill="x")
    ttk.Button(target_buttons, text="Refresh list", command=lambda: refresh()).pack(fill="x", pady=2)
    allow_target_button = ttk.Button(
        target_buttons, text="Allow selected window", style="Accent.TButton",
        command=lambda: allow(), state="disabled" if ui_test_screen2 else "normal",
    )
    allow_target_button.pack(fill="x", pady=2)
    ttk.Button(target_buttons, text="Privacy & data use…",
               command=lambda: open_about()).pack(fill="x", pady=2)
    ttk.Label(target_panel, text="Capture is limited to this window's client area. Select and allow it before monitoring.",
              wraplength=190, justify="left").pack(anchor="w", pady=(7, 0))

    source_controls = ttk.Frame(left, style="Panel.TFrame")
    source_controls.pack(side="bottom", fill="x", pady=(10, 0))
    source_toggle = ttk.Button(source_controls, text="Input sources  ▾",
                               command=lambda: toggle_sources())
    source_toggle.pack(fill="x", pady=(0, 6))
    source_body = ttk.Frame(source_controls, style="Raised.TFrame", padding=8)
    source_body.pack(fill="x")
    ttk.Label(source_body, text="Preferences only — input capture is not connected.",
              wraplength=185, justify="left").pack(anchor="w", pady=(0, 5))
    input_source_vars = {}
    for label in ("Keyboard", "Mouse", "Controller"):
        input_source_vars[label] = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            source_body, text=label, variable=input_source_vars[label],
            command=lambda name=label: status.set(
                f"{name} preference changed; no external input is being captured."
            ),
        ).pack(anchor="w")

    center_header = ttk.Frame(center, style="Panel.TFrame")
    center_header.pack(fill="x")
    ttk.Label(center_header, text="Game Monitor", style="Title.TLabel").pack(side="left", anchor="w")
    live_badge = tk.StringVar(value="●  PREVIEW STOPPED")
    ttk.Label(center_header, textvariable=live_badge, foreground="#E7BD70").pack(side="right", anchor="e")
    ttk.Label(center, text="Selected-window observation · local scope · no external input control",
              style="Muted.TLabel").pack(anchor="w", pady=(2, 10))
    preview_toolbar = ttk.Frame(center, style="Panel.TFrame")
    preview_toolbar.pack(fill="x", pady=(0, 8))
    preview_start_button = ttk.Button(preview_toolbar, text="Start preview", style="Accent.TButton",
                                      command=lambda: start_monitoring())
    preview_start_button.pack(side="left", padx=(0, 5))
    preview_pause_button = ttk.Button(preview_toolbar, text="Pause", command=lambda: pause_monitoring())
    preview_pause_button.pack(side="left", padx=5)
    preview_stop_button = ttk.Button(preview_toolbar, text="Stop and revoke", command=lambda: clear())
    preview_stop_button.pack(side="left", padx=5)
    learning_toolbar = ttk.Frame(center, style="Raised.TFrame", padding=(8, 7))
    learning_toolbar.pack(fill="x", pady=(0, 8))
    for label in ("Start learning — unavailable", "Pause learning", "Stop learning", "AI takeover — unavailable"):
        ttk.Button(learning_toolbar, text=label, state="disabled").pack(side="left", padx=3)
    ttk.Label(center, text="External keyboard/mouse capture, game training and AI takeover have no connected backend.",
              wraplength=700, justify="left").pack(anchor="w", pady=(0, 7))
    toolbar_top = ttk.Frame(center, style="Panel.TFrame")
    toolbar_top.pack(fill="x", pady=(0, 4))
    toolbar_bottom = ttk.Frame(center, style="Panel.TFrame")
    toolbar_bottom.pack(fill="x", pady=(0, 4))
    vision_scope_reviewed = tk.BooleanVar(value=False)
    vision_scope_review_check = ttk.Checkbutton(
        toolbar_bottom,
        text="I reviewed this selected image and its blacked-out exclusions; allow one vision request",
        variable=vision_scope_reviewed,
    )
    vision_scope_review_check.pack(side="left", anchor="w")
    canvas = tk.Canvas(center, width=720, height=420, bg="#111516", highlightthickness=1,
                       highlightbackground="#315778")
    canvas.pack(fill="both", expand=True, pady=6)
    offsets = ttk.Frame(center, style="Panel.TFrame")
    offsets.pack(fill="x", pady=(3, 0))
    ttk.Label(offsets, text="Exact crop origin in preview (px):").pack(side="left")
    offset_x = tk.StringVar(value="0")
    offset_y = tk.StringVar(value="0")
    offset_x_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_x)
    offset_x_box.pack(side="left", padx=(6, 2))
    offset_y_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_y)
    offset_y_box.pack(side="left", padx=2)
    status = tk.StringVar(value="Choose a window, then allow it to capture.")
    ttk.Label(center, textvariable=status, wraplength=720, justify="left").pack(anchor="w", pady=(5, 0))

    ttk.Label(right, text="CONTROL / LEARNING LOG", style="Section.TLabel").pack(anchor="w")
    ttk.Label(right, text="Live status and review activity", style="Muted.TLabel").pack(anchor="w", pady=(2, 7))
    right_log_frame = ttk.Frame(right, style="Panel.TFrame")
    right_log_frame.pack(fill="both", expand=True)
    log_scroll = ttk.Scrollbar(right_log_frame, orient="vertical")
    log_text_widget = tk.Text(right_log_frame, width=34, height=12, wrap="word", state="disabled",
                              bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
                              relief="flat", padx=8, pady=7, yscrollcommand=log_scroll.set)
    log_text_widget.pack(side="left", fill="both", expand=True)
    log_scroll.configure(command=log_text_widget.yview)
    log_scroll.pack(side="right", fill="y")
    auto_follow = tk.BooleanVar(value=True)
    ttk.Checkbutton(right, text="Auto-follow log (clear to scroll manually)",
                    variable=auto_follow).pack(anchor="w", pady=(5, 9))
    ttk.Separator(right).pack(fill="x", pady=7)
    analysis_text = tk.StringVar(value="No local analysis yet.")
    ttk.Label(right, text="LOCAL ANALYSIS", style="Section.TLabel").pack(anchor="w")
    ttk.Label(right, textvariable=analysis_text, justify="left", wraplength=270).pack(anchor="w", pady=(4, 8))
    ai_text = tk.StringVar(value="")
    ai_config_label = tk.StringVar(value="AI model: not configured (offline by default)")
    ttk.Label(right, textvariable=ai_config_label, wraplength=270).pack(anchor="w", pady=(2, 4))
    ai_toolbar = ttk.Frame(right, style="Panel.TFrame")
    ai_toolbar.pack(fill="x", pady=(3, 0))
    ai_toolbar_top = ttk.Frame(ai_toolbar, style="Panel.TFrame")
    ai_toolbar_top.pack(fill="x")
    ai_toolbar_bottom = ttk.Frame(ai_toolbar, style="Panel.TFrame")
    ai_toolbar_bottom.pack(fill="x")
    ttk.Button(ai_toolbar_top, text="Configure AI…", command=lambda: configure_ai()).pack(fill="x", pady=2)
    ai_inspect_button = ttk.Button(ai_toolbar_top, text="AI review selected scope…",
                                   command=lambda: inspect_with_ai())
    ai_inspect_button.pack(fill="x", pady=2)
    ai_read_button = ttk.Button(
        ai_toolbar_top, text="Read selected region (vision)…",
        command=lambda: inspect_with_ai("scope_reading"), state="disabled",
    )
    ai_read_button.pack(fill="x", pady=2)
    ai_accept_button = ttk.Button(ai_toolbar_bottom, text="Accept training label…",
                                  command=lambda: review_ai(True), state="disabled")
    ai_accept_button.pack(side="left", expand=True, fill="x", padx=(0, 2), pady=2)
    ai_reject_button = ttk.Button(ai_toolbar_bottom, text="Reject suggestion…",
                                  command=lambda: review_ai(False), state="disabled")
    ai_reject_button.pack(side="left", expand=True, fill="x", padx=(2, 0), pady=2)

    ai_content = feature_page_content["ai_assist"]
    ai_scope_summary = tk.StringVar(value="No selected scope. Return to Game Monitor and explicitly allow one window first.")
    ttk.Label(ai_content, textvariable=ai_config_label, style="Section.TLabel").pack(anchor="w")
    ttk.Label(ai_content, textvariable=ai_scope_summary, wraplength=1180,
              justify="left").pack(anchor="w", pady=(8, 10))
    ai_page_toolbar = ttk.Frame(ai_content, style="Panel.TFrame")
    ai_page_toolbar.pack(fill="x", pady=(0, 8))
    ai_page_config_button = ttk.Button(
        ai_page_toolbar, text="Configure AI…", command=lambda: configure_ai(),
    )
    ai_page_config_button.pack(side="left", padx=(0, 5))
    ai_page_inspect_button = ttk.Button(
        ai_page_toolbar, text="AI review selected scope…", command=lambda: inspect_with_ai(),
        state="disabled",
    )
    ai_page_inspect_button.pack(side="left", padx=5)
    ai_page_read_button = ttk.Button(
        ai_page_toolbar, text="Read selected region (vision)…",
        command=lambda: inspect_with_ai("scope_reading"), state="disabled",
    )
    ai_page_read_button.pack(side="left", padx=5)
    ai_page_vision_check = ttk.Checkbutton(
        ai_page_toolbar,
        text="Reviewed selected image and blacked-out exclusions; allow one vision request",
        variable=vision_scope_reviewed,
    )
    ai_page_vision_check.pack(side="left", padx=5)
    ai_page_accept_button = ttk.Button(
        ai_page_toolbar, text="Accept training label…", command=lambda: review_ai(True),
        state="disabled",
    )
    ai_page_accept_button.pack(side="left", padx=5)
    ai_page_reject_button = ttk.Button(
        ai_page_toolbar, text="Reject suggestion…", command=lambda: review_ai(False),
        state="disabled",
    )
    ai_page_reject_button.pack(side="left", padx=5)
    ttk.Button(ai_page_toolbar, text="Privacy & data use…",
               command=lambda: open_about()).pack(side="left", padx=(10, 4))
    ttk.Label(ai_content, text="AI RESPONSE / REVIEW STATE", style="Section.TLabel").pack(anchor="w", pady=(4, 5))
    ai_detail_frame = ttk.Frame(ai_content, style="Panel.TFrame")
    ai_detail_frame.pack(fill="both", expand=True)
    ai_detail_scroll = ttk.Scrollbar(ai_detail_frame, orient="vertical")
    ai_detail_text = tk.Text(
        ai_detail_frame, height=18, wrap="word", state="disabled",
        bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
        relief="flat", padx=10, pady=8, yscrollcommand=ai_detail_scroll.set,
    )
    ai_detail_text.pack(side="left", fill="both", expand=True)
    ai_detail_scroll.configure(command=ai_detail_text.yview)
    ai_detail_scroll.pack(side="right", fill="y")
    ttk.Label(right, text="AI REVIEW", style="Section.TLabel").pack(anchor="w", pady=(3, 0))
    ai_result_frame = ttk.Frame(right, style="Panel.TFrame")
    ai_result_frame.pack(fill="x", expand=False, pady=(4, 6))
    ai_result_scroll = ttk.Scrollbar(ai_result_frame, orient="vertical")
    ai_result_text = tk.Text(
        ai_result_frame, width=34, height=9, wrap="word", state="disabled",
        bg="#111516", fg="#C6D3DF", insertbackground="#FFFFFF",
        relief="flat", padx=8, pady=7, yscrollcommand=ai_result_scroll.set,
    )
    ai_result_text.pack(side="left", fill="both", expand=True)
    ai_result_scroll.configure(command=ai_result_text.yview)
    ai_result_scroll.pack(side="right", fill="y")
    ttk.Label(ai_content, textvariable=status, wraplength=1180,
              justify="left").pack(anchor="w", pady=(8, 0))

    def sync_ai_detail(*_args):
        text = ai_text.get() or "No AI result. Configure a provider and explicitly confirm each request."
        replace_text_contents(ai_detail_text, text)
        replace_text_contents(ai_result_text, text)

    ai_text.trace_add("write", sync_ai_detail)
    sync_ai_detail()

    footer = ttk.Frame(monitor_page, style="Panel.TFrame", padding=(12, 8))
    footer.pack(fill="x", padx=10, pady=(0, 10))
    ttk.Label(footer, text="EXPORT", style="Section.TLabel").pack(side="left", padx=(0, 12))
    export_training = tk.BooleanVar(value=True)
    export_model = tk.BooleanVar(value=True)
    export_log = tk.BooleanVar(value=False)
    ttk.Checkbutton(footer, text="Learning data", variable=export_training).pack(side="left", padx=5)
    ttk.Checkbutton(footer, text="Model (included in learning ZIP)", variable=export_model).pack(side="left", padx=5)
    ttk.Checkbutton(footer, text="AI operation / review log", variable=export_log).pack(side="left", padx=5)
    export_button = ttk.Button(footer, text="Export selected…", style="Accent.TButton",
                               command=lambda: export_selected(), state="disabled")
    export_button.pack(side="right", padx=(8, 0))
    ttk.Label(footer, text="Current model format stores its training examples and KNN model together.",
              wraplength=380, justify="left").pack(side="right", padx=8)

    items = []
    target = frame = photo = start = None
    source_label = source_rect = source_size = None
    frame_timestamp = None
    crop_mode = False
    mask_mode = False
    vision_masks = []
    reading_baseline = None
    reading_baseline_scope = None
    model = PlayStyle()
    model_source = None
    model_source_category = "unknown"
    temporal_policy = None
    temporal_runtime_policy = None
    review_examples = ()
    imitation_strategy = tk.StringVar(master=root, value="PlayStyle")
    workspace_panel = None
    teach_controller = None
    imitate_controller = None
    learning_content = feature_page_content["learning_data"]
    learning_summary = tk.StringVar(value="No Signal Catch demonstration is loaded or trained yet.")
    ttk.Label(learning_content, text="CURRENT LOCAL DEMONSTRATION", style="Section.TLabel").pack(anchor="w")
    ttk.Button(learning_content, text="Privacy & local file use…",
               command=lambda: open_about()).pack(anchor="w", pady=(2, 6))
    ttk.Label(learning_content, textvariable=learning_summary, wraplength=1160,
              justify="left").pack(anchor="w", pady=(5, 10))
    learning_quality_summary = tk.StringVar(value=format_quality_summary(None))
    ttk.Label(learning_content, textvariable=learning_quality_summary, wraplength=1160,
              justify="left").pack(anchor="w", pady=(0, 10))
    ttk.Label(
        learning_content,
        text="Teach samples and the nearest-neighbor model share one local ZIP. Loading replaces the in-memory model only after confirmation. Exports create a new file and preserve existing files.",
        wraplength=1160, justify="left",
    ).pack(anchor="w", pady=(0, 12))
    learning_export_choices = ttk.Frame(learning_content, style="Panel.TFrame")
    learning_export_choices.pack(anchor="w", pady=(0, 10))
    ttk.Checkbutton(learning_export_choices, text="Learning data", variable=export_training).pack(side="left", padx=(0, 10))
    ttk.Checkbutton(learning_export_choices, text="Model (included in learning ZIP)", variable=export_model).pack(side="left", padx=10)
    ttk.Checkbutton(learning_export_choices, text="AI operation / review log", variable=export_log).pack(side="left", padx=10)
    learning_actions = ttk.Frame(learning_content, style="Panel.TFrame")
    learning_actions.pack(anchor="w", pady=(0, 10))
    ttk.Button(learning_actions, text="Load local learning ZIP…",
               command=lambda: load_model()).pack(side="left", padx=(0, 6))
    learning_export_button = ttk.Button(
        learning_actions, text="Export selected…", style="Accent.TButton",
        command=lambda: export_selected(), state="disabled",
    )
    learning_export_button.pack(side="left", padx=6)
    review_panel = ttk.Labelframe(
        learning_content, text="Review local examples", padding=8,
    )
    review_panel.pack(fill="x", pady=(0, 8))
    ttk.Label(
        review_panel,
        text=("Rows show numeric observations, action labels and known/unknown source. "
              "Select examples to remove; replacement models are built before any change. "
              "Retracting an AI label removes its training row while keeping the review history."),
        wraplength=1120, justify="left",
    ).pack(anchor="w", pady=(0, 5))
    review_count = tk.StringVar(master=root, value="No reviewable examples.")
    ttk.Label(review_panel, textvariable=review_count).pack(anchor="w", pady=(0, 4))
    review_table = ttk.Frame(review_panel)
    review_table.pack(fill="x", expand=True)
    review_table.columnconfigure(0, weight=1)
    review_tree = ttk.Treeview(
        review_table, columns=("source", "strategy", "time", "dx", "dy", "action"),
        show="headings", height=6, selectmode="extended",
    )
    for name, title, width in (
            ("source", "Source", 175), ("strategy", "Included in", 235),
            ("time", "Elapsed seconds", 150), ("dx", "dx", 100),
            ("dy", "dy", 100), ("action", "Action", 100)):
        review_tree.heading(name, text=title)
        review_tree.column(name, width=width, anchor="w", stretch=name in ("source", "strategy"))
    review_scroll = ttk.Scrollbar(review_table, orient="vertical", command=review_tree.yview)
    review_tree.configure(yscrollcommand=review_scroll.set)
    review_tree.grid(row=0, column=0, sticky="ew")
    review_scroll.grid(row=0, column=1, sticky="ns")
    remove_examples_button = ttk.Button(
        review_panel, text="Remove selected and retrain…", state="disabled",
        command=lambda: remove_reviewed_examples(),
    )
    remove_examples_button.pack(anchor="w", pady=(5, 0))
    review_tree.bind(
        "<<TreeviewSelect>>",
        lambda _event: remove_examples_button.configure(
            state="normal" if review_tree.selection() else "disabled"
        ),
    )
    workspace_panel = LearningWorkspacePanel(
        learning_content, tk, ttk, messagebox, filedialog, simpledialog,
        lambda selected_path: load_model(selected_path),
        get_model=lambda: model,
        get_model_source=lambda: model_source,
        get_temporal_model=lambda: temporal_policy,
        get_active_strategy=lambda: imitation_strategy.get(),
    )
    imitate_strategy_panel = ttk.Frame(feature_page_content["imitate"], style="Panel.TFrame")
    imitate_strategy_panel.pack(fill="x", pady=(0, 8))
    ttk.Label(imitate_strategy_panel, text="Selected local strategy", style="Section.TLabel").pack(anchor="w")
    strategy_buttons = ttk.Frame(imitate_strategy_panel, style="Panel.TFrame")
    strategy_buttons.pack(anchor="w", pady=(3, 2))
    playstyle_strategy_button = ttk.Radiobutton(
        strategy_buttons, text="PlayStyle (position model)", variable=imitation_strategy,
        value="PlayStyle", command=lambda: select_imitation_strategy("PlayStyle"),
    )
    playstyle_strategy_button.pack(side="left", padx=(0, 10))
    temporal_strategy_button = ttk.Radiobutton(
        strategy_buttons, text="Temporal imitation (sequence model)", variable=imitation_strategy,
        value="Temporal", command=lambda: select_imitation_strategy("Temporal"),
        state="disabled",
    )
    temporal_strategy_button.pack(side="left")
    imitation_strategy_status = tk.StringVar(
        master=root,
        value="PlayStyle is selected. Temporal imitation is opt-in and needs a compatible discrete Teach set or v5 ZIP.",
    )
    ttk.Label(imitate_strategy_panel, textvariable=imitation_strategy_status,
              wraplength=1120, justify="left").pack(anchor="w", pady=(2, 0))
    ttk.Label(learning_content, textvariable=status, wraplength=1160,
              justify="left").pack(anchor="w", pady=(8, 0))
    session = AnalysisSession()
    ai_send_gate = OneShotSendGate()
    ai_config = None
    ai_inspection = ai_observation = None
    ai_reviewed = False
    ai_reviews = ReviewLedger()
    ai_results = Queue(maxsize=1)
    preview_results = Queue(maxsize=1)
    preview_lock = Lock()
    preview_stop_event = None
    preview_poll_after = None
    preview_generation = 0
    preview_running = False
    source_controls_open = True
    ai_worker_busy = False
    ai_worker_token = None
    ai_worker_after = None
    ai_worker_scope = None
    log_lines = []

    def toggle_sources():
        nonlocal source_controls_open
        source_controls_open = not source_controls_open
        if source_controls_open:
            source_body.pack(fill="x")
            source_toggle.configure(text="Input sources  ▾")
        else:
            source_body.pack_forget()
            source_toggle.configure(text="Input sources  ▸")

    def append_log_event(message):
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        append_bounded_log(log_lines, f"{timestamp}  {message}")
        log_text_widget.configure(state="normal")
        log_text_widget.delete("1.0", "end")
        log_text_widget.insert("end", "\n\n".join(log_lines))
        log_text_widget.configure(state="disabled")
        if auto_follow.get():
            log_text_widget.see("end")

    def record_status(*_args):
        message = status.get().strip()
        if not message or log_lines and log_lines[-1].endswith("  " + message):
            return
        append_log_event(message)

    status.trace_add("write", record_status)
    record_status()

    def update_monitor_buttons():
        has_target = target is not None and frame is not None
        preview_start_button.configure(state="normal" if has_target and not preview_running else "disabled")
        preview_pause_button.configure(state="normal" if preview_running else "disabled")
        preview_stop_button.configure(state="normal" if has_target or preview_running else "disabled")
        if preview_running:
            live_badge.set("●  PREVIEW LIVE")
        elif has_target:
            live_badge.set("●  PREVIEW PAUSED")
        else:
            live_badge.set("●  PREVIEW STOPPED")

    def update_export_button():
        wants_package = export_training.get() or export_model.get()
        package_ready = model is not None and model.ready
        log_ready = bool(log_lines or ai_reviews.records)
        requested_ready = (wants_package and package_ready) or (export_log.get() and log_ready)
        export_button.configure(state="normal" if requested_ready else "disabled")
        learning_export_button.configure(state="normal" if requested_ready else "disabled")
        refresh_learning_summary()

    def refresh_learning_summary():
        sample_count = model.sample_count if model is not None else 0
        ready = model is not None and model.ready
        source = Path(model_source).name if model_source and Path(model_source).name else "in-memory session"
        learning_quality_summary.set(
            format_quality_summary(getattr(model, "teach_quality", None))
        )
        if sample_count == 0:
            learning_summary.set("No samples are stored. Start Teach to record a new in-app Signal Catch demonstration.")
        else:
            readiness = "ready to imitate" if ready else "not ready to imitate (needs at least 12 samples and two actions)"
            learning_summary.set(f"{sample_count} samples · {readiness} · Source: {source}. Screenshots are not stored.")
        if workspace_panel is not None:
            workspace_panel.update_active_model()

    def render_review_examples():
        for iid in review_tree.get_children(""):
            review_tree.delete(iid)
        for item in review_examples:
            temporal = item.temporal_order is not None
            timestamp, dx, dy, action = item.row
            included_in = (
                "Incomplete Teach · " if item.round_completed is False else ""
            ) + ("PlayStyle + Temporal" if temporal else "PlayStyle")
            review_tree.insert("", "end", iid=item.example_id, values=(
                item.source_category,
                included_in,
                f"{timestamp:.6f}", f"{dx:.3f}", f"{dy:.3f}", str(action),
            ))
        incomplete_count = sum(item.round_completed is False for item in review_examples)
        incomplete_note = (
            f" · {incomplete_count} row(s) from interrupted Teach (not a completed round)"
            if incomplete_count else ""
        )
        review_count.set(
            f"{len(review_examples)} numeric example(s) · "
            f"{sum(item.source_category == 'reviewed_ai_annotation' for item in review_examples)} "
            f"reviewed AI label(s){incomplete_note} · screenshots are not stored."
            if review_examples else "No reviewable examples."
        )
        remove_examples_button.configure(state="disabled")

    def selected_imitation_policy():
        if imitation_strategy.get() == "Temporal":
            return temporal_runtime_policy or UnavailableTemporalPolicy()
        return model

    def update_imitation_strategy_controls():
        temporal_available = temporal_policy is not None
        temporal_strategy_button.configure(state="normal" if temporal_available else "disabled")
        if imitation_strategy.get() == "Temporal":
            if temporal_available:
                imitation_strategy_status.set(
                    "Temporal imitation is explicitly selected. It uses only sequential, labeled in-app Teach observations; unknown states stop."
                )
            else:
                imitation_strategy_status.set(
                    "Temporal remains selected but is unavailable. Imitate is disabled until a compatible temporal model is loaded; no PlayStyle fallback is used."
                )
        else:
            imitation_strategy_status.set(
                "PlayStyle is explicitly selected. Temporal models are never activated automatically."
            )

    def apply_selected_imitation_policy():
        if imitate_controller is None:
            return
        candidate = selected_imitation_policy()
        if imitate_controller.policy is candidate:
            imitate_controller.refresh_policy_state()
            return
        imitate_controller.stop("The selected local strategy changed; the in-app round was stopped.")
        imitate_controller.set_policy(candidate)

    def select_imitation_strategy(strategy):
        if strategy not in ("PlayStyle", "Temporal"):
            imitation_strategy.set("PlayStyle")
            return
        if strategy == "Temporal" and temporal_policy is None:
            imitation_strategy.set("Temporal")
            update_imitation_strategy_controls()
            apply_selected_imitation_policy()
            status.set("Temporal imitation is unavailable. No fallback strategy was selected.")
            return
        imitation_strategy.set(strategy)
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        status.set(f"{strategy} is selected for the next in-app Imitate round.")

    def remove_reviewed_examples():
        nonlocal model, temporal_policy, temporal_runtime_policy, review_examples
        nonlocal model_source, model_source_category
        selected_ids = tuple(review_tree.selection())
        if not selected_ids:
            status.set("Select one or more examples to remove.")
            return
        try:
            rebuilt = rebuild_after_removal(
                review_examples, selected_ids, current_play_style=model,
                current_temporal=temporal_policy,
            )
        except (ValueError, RuntimeError, MemoryError) as error:
            status.set(f"Retraining failed; existing models and examples were kept. {error}")
            return
        removed = tuple(item for item in review_examples if item.example_id in selected_ids)
        ai_removed = sum(item.source_category == "reviewed_ai_annotation" for item in removed)
        if not rebuilt.examples:
            replacement_description = (
                "the empty, untrained state; all training rows will be cleared and Imitate will be disabled"
            )
        elif not rebuilt.play_style.ready:
            replacement_description = (
                "an untrained PlayStyle state; the remaining numeric examples will be kept and "
                "PlayStyle Imitate will remain disabled"
            )
        else:
            replacement_description = "the validated retrained model"
        if not messagebox.askokcancel(
                "Remove examples and retrain",
                f"Remove {len(removed)} selected numeric row(s) and replace the local model(s) with "
                f"{replacement_description}? "
                f"{ai_removed} reviewed AI label(s) will be retracted. Existing review history remains in the session log.",
                parent=root,
        ):
            status.set("Example removal cancelled; current models and rows were kept.")
            return
        model = rebuilt.play_style
        temporal_policy = rebuilt.temporal
        temporal_runtime_policy = (
            TemporalPolicyAdapter(temporal_policy) if temporal_policy is not None else None
        )
        review_examples = rebuilt.examples
        model_source = "Retrained from reviewed local examples"
        model_source_category = aggregate_source_categories(
            item.source_category for item in review_examples
        )
        if teach_controller is not None:
            teach_controller.set_policy(model)
        apply_selected_imitation_policy()
        if ai_removed:
            append_log_event(
                f"AI review: user retracted {ai_removed} accepted training label(s); "
                "the historical review record is retained for this session."
            )
        render_review_examples()
        refresh_learning_summary()
        update_imitation_strategy_controls()
        update_export_button()
        status.set(format_example_removal_status(
            len(removed), ai_removed, len(review_examples), model.ready,
            temporal_policy is not None,
        ))

    def game_demonstration_changed(updated, rows, source_category, *, completed):
        nonlocal model, temporal_policy, temporal_runtime_policy
        nonlocal review_examples, model_source, model_source_category
        model = updated
        model_source = (
            "Unsaved in-app Teach demonstration" if completed else
            "Interrupted in-app Teach demonstration (incomplete; no round result recorded)"
        )
        model_source_category = source_category
        temporal_policy = None
        temporal_indices = ()
        temporal_segments = ()
        if completed and rows and all(type(row[3]) is int for row in rows):
            try:
                temporal_policy = TemporalImitation.fit(
                    rows, [0] * len(rows),
                )
                temporal_indices = tuple(range(len(rows)))
                temporal_segments = tuple(temporal_policy.to_dict()["segments"])
            except ValueError:
                temporal_policy = None
        temporal_runtime_policy = (
            TemporalPolicyAdapter(temporal_policy) if temporal_policy is not None else None
        )
        review_examples = examples_from_rows(
            rows, source_category, temporal_indices, temporal_segments,
            round_completed=completed,
        )
        render_review_examples()
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        refresh_learning_summary()

    def load_review_examples(candidate):
        nonlocal review_examples
        rows = candidate.recorded_samples()
        if hasattr(candidate, "model") and hasattr(candidate, "temporal_model"):
            source = candidate.sample_sources
            temporal_indices = candidate.temporal_indices
            temporal_segments = (
                candidate.temporal_model.to_dict()["segments"]
                if candidate.temporal_model is not None else ()
            )
        else:
            category = getattr(candidate, "source_category", "unknown")
            if type(category) is not str or category not in SOURCE_CATEGORIES:
                category = "unknown"
            source = (category,) * len(rows)
            temporal_indices = ()
            temporal_segments = ()
        review_examples = examples_from_rows(
            rows, source, temporal_indices, temporal_segments,
        )
        render_review_examples()

    def update_ai_scope_summary():
        if frame is None or source_rect is None or source_label is None:
            ai_scope_summary.set("No selected scope. Return to Game Monitor and explicitly allow one window or choose one display region.")
            return
        preview_state = "paused" if not preview_running else "live"
        ai_scope_summary.set(
            f"Selected scope: {source_label} · rectangle {source_rect} · frame {frame_timestamp or 'timestamp unavailable'} · preview {preview_state}. "
            f"The current image is {frame.width}×{frame.height}; {len(vision_masks)} black exclusion mask(s) are applied before vision. "
            "Signal Catch review uses one 480×300 crop; read-only vision can read this bounded selected region (up to 8192 px per side, 16 million pixels, 2 MiB PNG). Each request requires a fresh review and confirmation."
        )

    def update_ai_buttons():
        inspect_state = "normal" if frame is not None and not ai_worker_busy else "disabled"
        ai_inspect_button.configure(state=inspect_state)
        ai_page_inspect_button.configure(state=inspect_state)
        read_state = (
            "normal" if frame is not None and not ai_worker_busy
            and ai_config is not None and ai_config.modality == "vision" else "disabled"
        )
        ai_read_button.configure(state=read_state)
        ai_page_read_button.configure(state=read_state)
        vision_scope_review_check.configure(state="disabled" if ai_worker_busy else "normal")
        ai_page_vision_check.configure(state="disabled" if ai_worker_busy else "normal")
        suggestion = getattr(ai_inspection, "suggestion", None)
        actionable = suggestion is not None and suggestion.action is not None and not ai_reviewed
        for button in (ai_accept_button, ai_reject_button):
            button.configure(state="normal" if actionable else "disabled")
        for button in (ai_page_accept_button, ai_page_reject_button):
            button.configure(state="normal" if actionable else "disabled")
        update_ai_scope_summary()
        update_export_button()

    def invalidate_analysis():
        nonlocal ai_inspection, ai_observation, ai_reviewed, ai_worker_scope
        ai_send_gate.revoke()
        session.invalidate()
        ai_worker_scope = None
        vision_scope_reviewed.set(False)
        analysis_text.set("")
        ai_inspection = ai_observation = None
        ai_reviewed = False
        if ai_worker_busy:
            ai_text.set("Scope or model configuration changed. A request already sent cannot be recalled; its response will be discarded.")
        else:
            ai_text.set("")
        update_ai_buttons()

    def discard_preview_results():
        with preview_lock:
            while True:
                try:
                    _token, image, _timestamp, _error = preview_results.get_nowait()
                except Empty:
                    return
                if image is not None:
                    image.close()

    def stop_monitoring(paused=False):
        nonlocal preview_stop_event, preview_poll_after, preview_generation, preview_running
        with preview_lock:
            if preview_stop_event is not None:
                preview_stop_event.set()
            preview_stop_event = None
            preview_running = False
            preview_generation += 1
        if preview_poll_after is not None:
            try:
                root.after_cancel(preview_poll_after)
            except tk.TclError:
                pass
            preview_poll_after = None
        discard_preview_results()
        if paused and target is not None:
            live_badge.set("●  PREVIEW PAUSED")
        else:
            live_badge.set("●  PREVIEW STOPPED")
        update_monitor_buttons()

    def publish_preview(entry, stop_event):
        return publish_preview_entry(
            preview_results, preview_lock, entry, stop_event, lambda: preview_generation,
        )

    def stop_worker_for_scope_error(token, stop_event, reason):
        return publish_preview_failure(
            preview_results, preview_lock, token, stop_event, reason,
            lambda: preview_generation,
        )

    def monitor_frames(authorized_target, authorized_rect, authorized_masks, token, stop_event):
        while not stop_event.is_set():
            try:
                if not foreground_scope_is_current(api, authorized_target):
                    raise PermissionError("Foreground or selected-window authorization changed")
                image = authorized_monitor_snapshot(
                    api, authorized_target, authorized_rect, authorized_masks,
                )
                if stop_event.is_set():
                    image.close()
                    return
                if not foreground_scope_is_current(api, authorized_target):
                    image.close()
                    raise PermissionError("Foreground or selected-window authorization changed")
                captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
                publish_preview((token, image, captured_at, None), stop_event)
            except PermissionError:
                stop_worker_for_scope_error(
                    token, stop_event,
                    "Foreground or selected-window authorization changed; preview was cleared.",
                )
                return
            except Exception as error:
                detail = str(error) if isinstance(error, (OSError, ValueError, MemoryError)) else type(error).__name__
                stop_worker_for_scope_error(token, stop_event, detail)
                return
            if stop_event.wait(0.25):
                return

    def poll_preview():
        nonlocal frame, photo, frame_timestamp, preview_poll_after
        preview_poll_after = None
        if preview_running and not foreground_scope_is_current(api, target):
            clear("Foreground or selected-window authorization changed; preview and scope were cleared.")
            return
        while True:
            try:
                token, image, captured_at, error = preview_results.get_nowait()
            except Empty:
                break
            if token != preview_generation or not preview_running:
                if image is not None:
                    image.close()
                continue
            if not preview_delivery_is_current(api, target, token, preview_generation, preview_running):
                if image is not None:
                    image.close()
                clear("Foreground or selected-window authorization changed; preview and scope were cleared.")
                return
            if error:
                clear("Monitoring stopped; selected window is no longer available: " + error)
                break
            invalidate_analysis()
            previous = frame
            if previous is not None and previous.size != image.size:
                vision_masks.clear()
                clear_reading_baseline()
            frame = image
            frame_timestamp = captured_at
            if previous is not None:
                previous.close()
            show()
        update_monitor_buttons()
        if preview_running:
            preview_poll_after = root.after(50, poll_preview)

    def start_monitoring():
        nonlocal preview_stop_event, preview_generation, preview_running
        if target is None or frame is None:
            status.set("Select and allow one window before starting preview.")
            return
        if preview_running:
            return
        if not foreground_scope_is_current(api, target):
            clear("Foreground or selected-window authorization could not be verified; scope was cleared and preview did not start.")
            return
        authorized_target, authorized_rect = target, source_rect
        authorized_masks = tuple(vision_masks)
        with preview_lock:
            preview_generation += 1
            token = preview_generation
            preview_stop_event = Event()
            preview_running = True
        try:
            Thread(target=monitor_frames,
                   args=(authorized_target, authorized_rect, authorized_masks,
                         token, preview_stop_event),
                   daemon=True).start()
        except RuntimeError:
            preview_running = False
            preview_stop_event = None
            status.set("Preview thread could not start. No capture is running.")
            update_monitor_buttons()
            return
        status.set("Selected-window preview is live at up to four snapshots per second.")
        update_monitor_buttons()
        preview_poll_after = root.after(50, poll_preview)

    def pause_monitoring():
        if not preview_running:
            status.set("Preview is already paused or stopped.")
            return
        stop_monitoring(paused=True)
        status.set("Preview paused. The selected-window authorization remains active until Stop or focus loss.")

    def handle_focus_loss(_event=None):
        if active_page not in ("monitor", "ai_assist") or (not preview_running and frame is None):
            return
        if not authorized_source_is_current(api, target, source_label):
            clear("ShadowPlayer lost foreground focus or the selected window changed; scope was cleared.")

    def clear(message="Preview cleared"):
        nonlocal target, frame, photo, start, source_label, source_rect, source_size, crop_mode, mask_mode, frame_timestamp
        stop_monitoring()
        canvas.delete("all")
        if frame is not None:
            frame.close()
        clear_reading_baseline()
        vision_masks.clear()
        target = frame = photo = start = None
        source_label = source_rect = source_size = None
        frame_timestamp = None
        crop_mode = False
        mask_mode = False
        invalidate_analysis()
        status.set(message)
        update_monitor_buttons()

    def refresh():
        clear("Choose a window to begin.")
        picker.set("")
        items.clear()
        if ui_test_screen2:
            picker.configure(values=())
            allow_target_button.configure(state="disabled")
            status.set("Screen 2 UI test mode: external windows and display capture are disabled.")
            return
        try:
            items.extend(api.targets())
        except OSError as error:
            status.set(str(error))
        picker["values"] = [f"{t.title}  •  PID {t.pid}  •  {t.handle:#x}" for t in items]
        allow_target_button.configure(state="normal" if items else "disabled")

    def open_external(url):
        try:
            opened = webbrowser.open(url, new=2, autoraise=True)
        except (OSError, webbrowser.Error) as error:
            home_feedback.set(f"Could not open the requested link: {error}")
            return
        if opened:
            home_feedback.set("Opened the selected link in your browser.")
        else:
            home_feedback.set("The browser did not confirm opening the selected link.")

    def render_recent_projects():
        for child in recent_project_list.winfo_children():
            child.destroy()
        if not recent_learning_projects:
            recent_empty_state.pack(anchor="w")
            return
        recent_empty_state.pack_forget()
        for entry in recent_learning_projects[:5]:
            label = f"{entry['name']}  ·  {entry['sample_count']} samples"
            ttk.Button(
                recent_project_list, text=label, command=lambda item=entry: load_recent_project(item),
            ).pack(fill="x", pady=2)
        if len(recent_learning_projects) > 5:
            ttk.Label(
                recent_project_list, text=f"Showing 5 of {len(recent_learning_projects)} local projects.",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=(4, 0))

    def show_home_panel():
        home_quick_links.pack_forget()
        home_recent_projects.pack_forget()
        if home_panel_mode.get() == "recent_projects":
            render_recent_projects()
            home_recent_projects.pack(fill="both", expand=True, pady=(8, 0))
        else:
            home_quick_links.pack(fill="both", expand=True, pady=(8, 0))

    def show_home_section(section):
        content = {
            "overview": (
                "Welcome to ShadowPlayer",
                "A local-first player workspace for reviewing authorized views, learning examples, and optional AI assistance.",
                True, True,
            ),
            "learning": (
                "Learning and AI",
                "Signal Catch supports local demonstrations and reviewed assistance. External-game training and AI takeover are unavailable because this preview has no connected game-control backend.",
                False, True,
            ),
            "scope": (
                "Safety and scope",
                "The monitor captures only a window you explicitly select. Focus loss, stop, window changes, or closing the app clears the preview. No input is captured from another application.",
                True, False,
            ),
        }.get(section)
        if content is None:
            return
        heading, copy, show_capability, show_learning = content
        home_section_heading.set(heading)
        home_section_copy.set(copy)
        if show_capability:
            home_capability_card.pack(fill="x", pady=4)
        else:
            home_capability_card.pack_forget()
        if show_learning:
            home_learning_card.pack(fill="x", pady=4)
        else:
            home_learning_card.pack_forget()
        for key, button in home_section_buttons.items():
            button.configure(style="Accent.TButton" if key == section else "TButton")

    def show_page(page):
        nonlocal active_page
        if page not in page_frames or page == active_page:
            return
        if active_page == "learning_data" and not workspace_panel.confirm_pending_changes():
            return
        previous_page = active_page
        for action in page_transition_actions(previous_page, page):
            if action == "stop_play":
                if teach_controller is not None:
                    teach_controller.stop("Teach page left; the in-app round and short-term memory were cleared.")
                if imitate_controller is not None:
                    imitate_controller.stop("Imitate page left; the in-app round and short-term memory were cleared.")
            elif action == "pause_scope":
                if preview_running:
                    pause_monitoring()
                else:
                    status.set("AI assist opened with a paused, user-authorized scope. No new frame was captured.")
            elif action == "clear_scope":
                clear("Page changed; the selected external scope and retained frame were cleared.")
        active_page = page
        if page in ("monitor", "ai_assist"):
            scope_check_loop.start()
        else:
            scope_check_loop.stop()
        page_frames[page].tkraise()
        for nav_page, button in app_nav_buttons.items():
            button.configure(style="Accent.TButton" if nav_page == page else "TButton")
        if page == "home":
            show_home_panel()
        elif page == "monitor":
            if previous_page == "ai_assist" and frame is not None:
                status.set("AI assist closed. The selected frame is retained but preview remains stopped; choose Start preview to resume.")
                update_monitor_buttons()
            else:
                refresh()
        elif page == "ai_assist":
            update_ai_scope_summary()
            if frame is None:
                status.set("No AI scope is active. Return to Game Monitor and explicitly allow a window or display region.")
        elif page == "learning_data":
            refresh_learning_summary()

    def record_recent_project(path, sample_count):
        nonlocal recent_learning_projects
        try:
            resolved = str(Path(path).resolve())
        except (OSError, RuntimeError) as error:
            home_feedback.set(f"The learning ZIP was saved or loaded, but its recent link was not recorded: {error}")
            return
        if resolved.startswith(("\\\\", "//")):
            home_feedback.set("Network paths are excluded from Recent learning projects.")
            return
        row = {
            "path": resolved,
            "name": Path(resolved).name[:128],
            "sample_count": int(sample_count),
            "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        recent_learning_projects = _valid_recent_projects(
            [row] + [item for item in recent_learning_projects if item["path"] != resolved]
        )
        render_recent_projects()
        if home_storage_consent.get():
            try:
                saved = save_app_preferences(
                    preferences_file, home_panel_mode.get(), True, recent_learning_projects,
                )
            except (OSError, ValueError, TypeError) as error:
                home_feedback.set(f"Recent project is session-only; local preference save failed: {error}")
            else:
                if not saved:
                    home_feedback.set("Recent project is session-only; a local preferences folder is unavailable.")

    def revoke_notice_acceptance():
        confirmed = messagebox.askyesno(
            "Withdraw notice acceptance",
            "Invalidate the remembered notice version and close ShadowPlayer? This does not remove projects or preferences. The notice will be shown again next time.",
            parent=root,
        )
        if not confirmed or not workspace_panel.confirm_pending_changes():
            return
        if not invalidate_notice_decision(notice_path):
            messagebox.showerror(
                "Notice decision unchanged",
                "The local decision could not be invalidated safely. ShadowPlayer will stay open.",
                parent=root,
            )
            return
        close_app(skip_unsaved=True)

    def open_about(parent=None):
        return open_about_dialog(parent or root, tk, ttk, open_external, revoke_notice_acceptance)

    def open_settings():
        dialog = tk.Toplevel(root)
        dialog.title("Settings — About, license and privacy")
        dialog.transient(root)
        screen_width, screen_height = dialog.winfo_screenwidth(), dialog.winfo_screenheight()
        width, height, x, y = notice_dialog_geometry(screen_width, screen_height)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.minsize(min(600, width), min(520, height))
        dialog.resizable(True, True)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        panel = ttk.Frame(dialog, padding=12, style="Panel.TFrame")
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        header = ttk.Frame(panel, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Settings · About, license and privacy",
                  style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header,
                  text=f"Notice version {NOTICE_VERSION} · Last updated {NOTICE_LAST_UPDATED}",
                  wraplength=760, justify="left").grid(row=1, column=0, sticky="w", pady=(3, 0))
        base_size = 11
        scale_state = [0]
        reader_font = tkfont.Font(dialog, family="Segoe UI", size=base_size)
        font_controls = ttk.Frame(header, style="Panel.TFrame")
        font_controls.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        ttk.Label(font_controls, text="Text size:").pack(side="left", padx=(0, 4))

        def adjust_settings_text(delta):
            minimum_step = -((base_size - 9) // 2)
            maximum_step = (26 - base_size + 1) // 2
            scale_state[0] = max(minimum_step, min(maximum_step, scale_state[0] + delta))
            reader_font.configure(size=scaled_font_size(base_size, scale_state[0]))

        ttk.Button(font_controls, text="A−", takefocus=True,
                   command=lambda: adjust_settings_text(-1)).pack(side="left", padx=2)
        ttk.Button(font_controls, text="A+", takefocus=True,
                   command=lambda: adjust_settings_text(1)).pack(side="left", padx=2)

        preferences = ttk.LabelFrame(panel, text="Home preferences", padding=8)
        preferences.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        mode = tk.StringVar(value=home_panel_mode.get())
        ttk.Radiobutton(preferences, text="Quick links — guide, Discord, and issue reporting",
                        variable=mode, value="quick_links", takefocus=True).pack(anchor="w", pady=2)
        ttk.Radiobutton(preferences, text="Recent learning projects — local ZIP shortcuts",
                        variable=mode, value="recent_projects", takefocus=True).pack(anchor="w", pady=2)
        consent = tk.BooleanVar(value=home_storage_consent.get())
        ttk.Checkbutton(
            preferences, text="Save this preference and recent local ZIP metadata on this device",
            variable=consent, takefocus=True,
        ).pack(anchor="w", pady=(6, 2))
        ttk.Label(
            preferences,
            text="This setting is independent of the startup notice. When off, recent project metadata stays in this session.",
            wraplength=760, justify="left",
        ).pack(anchor="w", pady=(2, 0))

        data_group = ttk.LabelFrame(panel, text="Privacy and data use — scroll to read", padding=6)
        data_group.grid(row=2, column=0, sticky="nsew", pady=6)
        data_group.columnconfigure(0, weight=1)
        data_group.rowconfigure(0, weight=1)
        data_text = tk.Text(
            data_group, wrap="word", font=reader_font, takefocus=True,
            bg="#111516", fg="#E3ECEE", insertbackground="#FFFFFF",
            relief="flat", padx=8, pady=8,
        )
        data_scroll = ttk.Scrollbar(data_group, orient="vertical", command=data_text.yview)
        data_text.configure(yscrollcommand=data_scroll.set)
        data_text.grid(row=0, column=0, sticky="nsew")
        data_scroll.grid(row=0, column=1, sticky="ns")
        data_text.insert("1.0", build_settings_data_summary(datetime.now().year))
        data_text.configure(state="disabled")

        def focus_next(_event=None):
            data_text.tk_focusNext().focus_set()
            return "break"

        def focus_previous(_event=None):
            data_text.tk_focusPrev().focus_set()
            return "break"

        data_text.bind("<Tab>", focus_next)
        data_text.bind("<Shift-Tab>", focus_previous)

        link_row = ttk.Frame(panel, style="Panel.TFrame")
        link_row.grid(row=3, column=0, sticky="ew", pady=(3, 4))
        for index, (label, url) in enumerate(LEGAL_LINKS):
            ttk.Button(link_row, text=label, takefocus=True,
                       command=lambda address=url: open_external(address)).grid(
                row=0, column=index, sticky="ew", padx=2,
            )
            link_row.columnconfigure(index, weight=1)

        def clear_recent_metadata():
            if not recent_learning_projects:
                home_feedback.set("There are no recent project links to clear.")
                return
            if not messagebox.askyesno(
                "Clear recent project links",
                "Remove only the recent ZIP path list from ShadowPlayer? The ZIP files themselves will not be changed.",
                parent=dialog,
            ):
                return
            if home_storage_consent.get():
                try:
                    saved = save_app_preferences(
                        preferences_file, home_panel_mode.get(), True, [],
                    )
                except (OSError, ValueError, TypeError) as error:
                    messagebox.showerror("Could not clear recent links", str(error), parent=dialog)
                    return
                if not saved:
                    messagebox.showerror(
                        "Could not clear recent links",
                        "Local preference storage is unavailable; no stored history was changed.",
                        parent=dialog,
                    )
                    return
            recent_learning_projects.clear()
            render_recent_projects()
            home_feedback.set("Recent project links cleared. The ZIP files were not changed.")

        footer = ttk.Frame(panel, style="Panel.TFrame")
        footer.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(footer, text="About / license and privacy…", takefocus=True,
                   command=lambda: open_about()).pack(side="left", padx=(0, 4))
        ttk.Button(footer, text="Clear recent project links…", takefocus=True,
                   command=clear_recent_metadata).pack(side="left", padx=4)

        def save_settings():
            home_panel_mode.set(mode.get() if mode.get() in HOME_PANEL_MODES else "quick_links")
            home_storage_consent.set(consent.get())
            try:
                persisted = save_app_preferences(
                    preferences_file, home_panel_mode.get(), home_storage_consent.get(),
                    recent_learning_projects,
                )
            except (OSError, ValueError, TypeError) as error:
                home_feedback.set(f"Settings apply for this session; local save failed: {error}")
            else:
                if persisted:
                    home_feedback.set(
                        "Home preference saved locally with consent." if consent.get()
                        else "Storage consent is off; the selected preference applies to this session only."
                    )
                else:
                    home_feedback.set("Settings apply for this session; local preferences storage is unavailable.")
            show_home_panel()
            dialog.destroy()

        ttk.Button(footer, text="Close", takefocus=True,
                   command=dialog.destroy).pack(side="right")
        ttk.Button(footer, text="Save", style="Accent.TButton", takefocus=True,
                   command=save_settings).pack(side="right", padx=4)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.after(0, data_text.focus_set)

    def replace_learning_model(candidate, path):
        nonlocal model, model_source, model_source_category
        nonlocal temporal_policy, temporal_runtime_policy
        resolved_source = str(Path(path).resolve())

        if hasattr(candidate, "model") and hasattr(candidate, "temporal_model"):
            replacement_model = candidate.model
            replacement_temporal = candidate.temporal_model
            replacement_category = candidate.source_category
        else:
            replacement_model = candidate
            replacement_temporal = None
            replacement_category = getattr(candidate, "source_category", "unknown")
        if type(replacement_category) is not str or replacement_category not in SOURCE_CATEGORIES:
            replacement_category = "unknown"

        def stop_and_clear_old_scope():
            if teach_controller is not None:
                teach_controller.stop("Learning package replaced; the in-app Teach round was stopped.")
            if imitate_controller is not None:
                imitate_controller.stop("Learning package replaced; the in-app Imitate round was stopped.")
            clear("Learning package loaded. Select and allow a window again; preview and analysis stopped.")

        model = confirmed_package_replacement(
            model, replacement_model, True, stop_and_clear_old_scope,
        )
        temporal_policy = replacement_temporal
        temporal_runtime_policy = (
            TemporalPolicyAdapter(temporal_policy) if temporal_policy is not None else None
        )
        model_source = resolved_source
        model_source_category = replacement_category
        if teach_controller is not None:
            teach_controller.set_policy(model)
        load_review_examples(candidate)
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        refresh_learning_summary()
        update_ai_buttons()

    def load_recent_project(entry):
        try:
            loaded = load_local_learning_package(entry["path"])
        except (OSError, ValueError, MemoryError, RuntimeError):
            home_feedback.set("The selected recent ZIP could not be loaded; no learning package was activated.")
            return
        confirmed = not model.sample_count or messagebox.askokcancel(
            "Replace local Signal Catch data",
            f"Load {loaded.sample_count} samples from {Path(entry['path']).name} and replace the current {model.sample_count} in-memory samples?",
            parent=root,
        )
        candidate = confirmed_learning_candidate(model, loaded, confirmed)
        if candidate is model:
            home_feedback.set("Learning ZIP load cancelled. The current model and samples were kept.")
            return
        replace_learning_model(candidate, entry["path"])
        status.set(f"Loaded local PlayStyle package ({model.sample_count} samples).")
        home_feedback.set(f"Loaded {Path(model_source).name} from Recent learning projects.")
        record_recent_project(model_source, model.sample_count)

    def clear_reading_baseline():
        nonlocal reading_baseline, reading_baseline_scope
        if reading_baseline is not None:
            reading_baseline.close()
        reading_baseline = None
        reading_baseline_scope = None

    def current_reading_scope_key():
        return (
            target.handle if target is not None else None,
            tuple(source_rect) if source_rect is not None else None,
            tuple(source_size) if source_size is not None else None,
            tuple(frame.size) if frame is not None else None,
        )

    def show():
        nonlocal photo
        canvas.update_idletasks()
        display_size = (max(320, canvas.winfo_width() - 8), max(180, canvas.winfo_height() - 8))
        canvas.delete("all")
        with frame.copy() as small:
            small.thumbnail(display_size, Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(small)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        scale_x = photo.width() / frame.width
        scale_y = photo.height() / frame.height
        for left, top, right, bottom in vision_masks:
            canvas.create_rectangle(
                left * scale_x, top * scale_y, right * scale_x, bottom * scale_y,
                fill="#000000", outline="#FF756C", width=2,
            )
        max_x = max(0, frame.width - ANALYSIS_SIZE[0])
        max_y = max(0, frame.height - ANALYSIS_SIZE[1])
        enabled = frame.width >= ANALYSIS_SIZE[0] and frame.height >= ANALYSIS_SIZE[1]
        offset_x_box.configure(to=max_x, state="normal" if enabled else "disabled")
        offset_y_box.configure(to=max_y, state="normal" if enabled else "disabled")
        try:
            if int(offset_x.get()) > max_x:
                offset_x.set(str(max_x))
            if int(offset_y.get()) > max_y:
                offset_y.set(str(max_y))
        except ValueError:
            offset_x.set("0")
            offset_y.set("0")
        update_ai_buttons()

    def allow():
        nonlocal frame, target, source_label, source_rect, source_size, frame_timestamp
        clear()
        index = picker.current()
        if not 0 <= index < len(items):
            status.set("Select a window first.")
            return
        try:
            target = items[index]
            frame = snapshot(api, target)
            frame_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            source_label = f"Window {target.title!r}, PID {target.pid}, client area"
            source_rect = (0, 0, target.size[0], target.size[1])
            source_size = target.size
            show()
            status.set("Window authorized. Start preview for continuous observation, or select a crop for analysis.")
            update_monitor_buttons()
        except (OSError, ValueError, MemoryError) as error:
            clear(str(error))

    def select_crop_at(origin):
        nonlocal frame, source_rect, crop_mode, mask_mode
        if preview_running:
            pause_monitoring()
        if frame is None or source_rect is None:
            status.set("Retain a preview before selecting a crop.")
            return
        if vision_masks:
            status.set("A masked image cannot be cropped again. Stop and re-select the source before creating a new crop.")
            return
        try:
            if target is not None and api.identify(target.handle) != target:
                clear("Window changed. Select it again.")
                return
            cropped = fixed_crop(frame, origin)
            if target is not None and api.identify(target.handle) != target:
                cropped.close()
                clear("Window changed. Select it again.")
                return
            invalidate_analysis()
            vision_masks.clear()
            mask_mode = False
            clear_reading_baseline()
            left, top, _, _ = source_rect
            source_rect = (left + origin[0], top + origin[1],
                           left + origin[0] + ANALYSIS_SIZE[0],
                           top + origin[1] + ANALYSIS_SIZE[1])
            previous = frame
            frame = cropped
            previous.close()
            crop_mode = False
            show()
            status.set("Exact 480x300 crop selected and shown. Press Analyze Signal Catch to inspect it.")
        except (OSError, ValueError, MemoryError) as error:
            status.set(str(error))

    def begin(event):
        nonlocal start, crop_mode
        if frame is None or photo is None or not (0 <= event.x < photo.width() and 0 <= event.y < photo.height()):
            return
        if crop_mode:
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                offset_x.set(str(origin[0]))
                offset_y.set(str(origin[1]))
                select_crop_at(origin)
            except (OSError, ValueError, MemoryError) as error:
                status.set(str(error) + " Click another upper-left point or clear the preview.")
            return
        if preview_running:
            pause_monitoring()
        invalidate_analysis()
        start = event.x, event.y

    def drag(event):
        if crop_mode and frame is not None and photo is not None:
            canvas.delete("outline")
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                valid = (origin[0] + ANALYSIS_SIZE[0] <= frame.width
                         and origin[1] + ANALYSIS_SIZE[1] <= frame.height)
                color = "#87f4ef" if valid else "#ff756c"
                width = ANALYSIS_SIZE[0] * photo.width() / frame.width
                height = ANALYSIS_SIZE[1] * photo.height() / frame.height
                canvas.create_rectangle(event.x, event.y, event.x + width, event.y + height,
                                        outline=color, width=2, tags="outline")
            except ValueError:
                pass
            return
        if start:
            canvas.delete("outline")
            outline = "#FF756C" if mask_mode else "#87f4ef"
            canvas.create_rectangle(*start, event.x, event.y, outline=outline, width=2, tags="outline")

    def finish(event):
        nonlocal frame, start, source_rect, mask_mode
        if not start:
            return
        first, start = start, None
        canvas.delete("outline")
        try:
            if target is not None and api.identify(target.handle) != target:
                clear("Window changed. Select it again.")
                return
            mapper = selection_outward if mask_mode else selection
            area = mapper(first, (event.x, event.y), (photo.width(), photo.height()), frame.size)
            if mask_mode:
                if len(vision_masks) >= 64:
                    raise ValueError("No more than 64 exclusion masks can be applied to one selected image")
                masked = apply_exclusion_masks(frame, (area,))
                previous = frame
                frame = masked
                previous.close()
                vision_masks.append(area)
                mask_mode = False
                vision_scope_reviewed.set(False)
                clear_reading_baseline()
                show()
                status.set(
                    f"Black exclusion mask {len(vision_masks)} applied to this selected image. "
                    "Review the black overlay, then separately confirm each vision request."
                )
                return
            if vision_masks:
                status.set("A masked image cannot be cropped again. Stop and re-select the source before creating a new crop.")
                return
            cropped = frame.crop(area)
            if target is not None and api.identify(target.handle) != target:
                cropped.close()
                clear("Window changed. Select it again.")
                return
            left, top, _, _ = source_rect
            new_rect = (left + area[0], top + area[1], left + area[2], top + area[3])
            vision_masks.clear()
            mask_mode = False
            vision_scope_reviewed.set(False)
            clear_reading_baseline()
            frame.close()
            frame = cropped
            source_rect = new_rect
            show()
            status.set(f"Kept source pixels {source_rect}. Select an exact 480x300 crop before analysis.")
        except (ValueError, MemoryError) as error:
            status.set(str(error))

    def select_fixed_crop():
        nonlocal crop_mode, start
        if preview_running:
            pause_monitoring()
        if frame is None or photo is None:
            status.set("Retain a preview before selecting a crop.")
            return
        if frame.width < ANALYSIS_SIZE[0] or frame.height < ANALYSIS_SIZE[1]:
            status.set("The retained preview is smaller than 480x300 pixels.")
            return
        invalidate_analysis()
        start = None
        crop_mode = True
        canvas.delete("outline")
        status.set("Click the box's upper-left corner, or enter exact x/y offsets below.")

    def select_crop_offsets():
        try:
            if not offset_x.get().isdigit() or not offset_y.get().isdigit():
                raise ValueError("Crop offsets must be nonnegative integers")
            select_crop_at((int(offset_x.get()), int(offset_y.get())))
        except ValueError as error:
            status.set(str(error))

    def begin_mask_selection():
        nonlocal mask_mode, crop_mode, start
        if preview_running:
            pause_monitoring()
        if frame is None or photo is None:
            status.set("Retain and select a local image region before adding an exclusion mask.")
            return
        invalidate_analysis()
        crop_mode = False
        mask_mode = True
        start = None
        canvas.delete("outline")
        status.set("Drag over sensitive content to black it out before local analysis or vision. Masks are shown in black.")

    def clear_exclusion_masks():
        if not vision_masks:
            status.set("There are no exclusion masks to clear.")
            return
        clear("Masked pixels cannot be recovered from this retained image. Re-select the source for a new unmasked capture.")

    def analyze():
        if preview_running:
            pause_monitoring()
        if frame is None or source_rect is None or source_size is None or source_label is None:
            invalidate_analysis()
            status.set("Retain a preview and select a crop first.")
            return
        try:
            analyzed_frame = apply_exclusion_masks(frame, vision_masks)
            try:
                analysis_model = selected_imitation_policy()
                selected_ready = bool(getattr(analysis_model, "ready", False))
                result = session.analyze(
                    analyzed_frame, api, target, source_label, source_rect, source_size,
                    model=analysis_model if selected_ready else None,
                    model_source=model_source if selected_ready else None,
                )
            finally:
                analyzed_frame.close()
            text = format_analysis(result)
            if imitation_strategy.get() == "Temporal" and temporal_policy is None:
                text += "\nTemporal remains selected but unavailable; no other model was used."
            analysis_text.set(text)
            status.set("Analysis used the retained image only; no game input was sent.")
        except (OSError, ValueError, MemoryError) as error:
            analysis_text.set("")
            if target is not None and "Window changed" in str(error):
                clear("Window changed. Select it again.")
            else:
                session.result = None
                status.set(str(error))

    def load_model(selected_path=None):
        from pathlib import Path

        if preview_running:
            pause_monitoring()
        path = selected_path or filedialog.askopenfilename(
            parent=root, title="Load local Signal Catch ZIP",
            filetypes=[("Signal Catch ZIP", "*.zip")],
        )
        if not path:
            return
        try:
            candidate = load_local_learning_package(path)
            confirmed = not model.sample_count or messagebox.askokcancel(
                "Replace local Signal Catch data",
                f"Load {candidate.sample_count} samples from {Path(path).name} and replace the current {model.sample_count} in-memory samples?",
                parent=root,
            )
            candidate = confirmed_learning_candidate(model, candidate, confirmed)
            if candidate is model:
                status.set("Learning ZIP load cancelled. The current model and samples were kept.")
                return
            replace_learning_model(candidate, path)
            status.set(f"Loaded local PlayStyle package ({model.sample_count} samples).")
            record_recent_project(model_source, model.sample_count)
        except (OSError, ValueError, MemoryError, RuntimeError):
            status.set("Local ZIP was rejected; the current learning package remains unchanged.")
        update_ai_buttons()

    def configure_ai():
        nonlocal ai_config
        dialog = tk.Toplevel(root)
        dialog.title("Configure AI provider")
        dialog.transient(root)
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        ttk.Label(
            panel,
            text="Text sends numeric dx/dy only. Vision sends the selected crop after per-request consent. Model support varies.",
            wraplength=540,
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        initial_provider = ai_config.provider if ai_config else "ollama_local"
        provider = tk.StringVar(value=PROVIDER_LABELS[initial_provider])
        provider_ids = {label: key for key, label in PROVIDER_LABELS.items()}

        def selected_provider():
            return provider_ids.get(provider.get(), "")

        default_mode, default_endpoint = provider_defaults(initial_provider)
        mode = tk.StringVar(value=ai_config.mode if ai_config else default_mode)
        endpoint = tk.StringVar(value=ai_config.endpoint if ai_config else default_endpoint)
        model_name = tk.StringVar(value=ai_config.model if ai_config else "")
        api_key = tk.StringVar(value=ai_config.api_key if ai_config else "")
        modality = tk.StringVar(value=ai_config.modality if ai_config else "text")
        ttk.Label(panel, text="Provider").grid(row=1, column=0, sticky="w", pady=(8, 2))
        provider_box = ttk.Combobox(
            panel, textvariable=provider, values=tuple(PROVIDER_LABELS.values()),
            state="readonly", width=48,
        )
        provider_box.grid(row=1, column=1, sticky="ew", pady=(8, 2))
        ttk.Label(panel, text="Connection mode").grid(row=2, column=0, sticky="w", pady=2)
        mode_box = ttk.Combobox(panel, textvariable=mode, values=("local", "cloud"), state="readonly", width=48)
        mode_box.grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Request mode").grid(row=3, column=0, sticky="w", pady=2)
        modality_box = ttk.Combobox(
            panel, textvariable=modality, values=("text", "vision"), state="readonly", width=48,
        )
        modality_box.grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Endpoint").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Entry(panel, textvariable=endpoint, width=52).grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Model").grid(row=5, column=0, sticky="w", pady=2)
        ttk.Entry(panel, textvariable=model_name).grid(row=5, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="API key (session only)").grid(row=6, column=0, sticky="w", pady=2)
        key_entry = ttk.Entry(panel, textvariable=api_key, show="•")
        key_entry.grid(row=6, column=1, sticky="ew", pady=2)
        panel.columnconfigure(1, weight=1)
        last_provider = [initial_provider]
        last_mode = [mode.get()]
        last_modality = [modality.get()]
        last_endpoint = [endpoint.get()]

        def endpoint_changed(*_args):
            nonlocal ai_config
            selected = endpoint.get()
            if selected != last_endpoint[0]:
                last_endpoint[0] = selected
                api_key.set("")
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Endpoint changed. The previous API key and AI result were cleared.")

        def update_fields(_event=None):
            provider_id = selected_provider()
            if provider_id != "custom":
                mode.set(provider_defaults(provider_id)[0])
            mode_box.configure(state="readonly" if provider_id == "custom" else "disabled")
            vision_allowed = provider_id != "deepseek"
            modality_box.configure(values=("text", "vision") if vision_allowed else ("text",))
            if not vision_allowed:
                modality.set("text")
            cloud = mode.get() == "cloud"
            key_entry.configure(state="normal" if cloud else "disabled")

        def provider_changed(_event=None):
            nonlocal ai_config
            selected = selected_provider()
            if selected != last_provider[0]:
                last_provider[0] = selected
                new_mode, default_url = provider_defaults(selected)
                mode.set(new_mode)
                endpoint.set(default_url)
                model_name.set("")
                api_key.set("")
                modality.set("text")
                last_mode[0] = new_mode
                last_modality[0] = "text"
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Provider changed. The previous API key and AI result were cleared.")
            update_fields()

        def mode_changed(_event=None):
            nonlocal ai_config
            selected = mode.get()
            if selected_provider() == "custom" and selected != last_mode[0]:
                last_mode[0] = selected
                api_key.set("")
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Connection mode changed. The previous key and AI result were cleared.")
            update_fields()

        def modality_changed(_event=None):
            selected = modality.get()
            if selected != last_modality[0]:
                last_modality[0] = selected
                invalidate_analysis()
                ai_text.set("")
                status.set("Request mode changed. The previous AI result was cleared.")

        def save_config():
            nonlocal ai_config
            candidate = ProviderConfig(
                mode.get(), endpoint.get().strip(), model_name.get().strip(),
                api_key.get() if mode.get() == "cloud" else "",
                selected_provider(), modality.get(),
            )
            try:
                candidate.validate()
            except ProviderError as error:
                messagebox.showerror("Invalid model configuration", str(error), parent=dialog)
                return
            invalidate_analysis()
            ai_config = candidate
            ai_config_label.set(
                f"AI model: {PROVIDER_LABELS[candidate.provider]} · {candidate.model} · "
                f"{candidate.modality} (session only; no connection yet)"
            )
            status.set("AI endpoint configured in memory. No model request has been sent.")
            dialog.destroy()

        provider_box.bind("<<ComboboxSelected>>", provider_changed)
        mode_box.bind("<<ComboboxSelected>>", mode_changed)
        modality_box.bind("<<ComboboxSelected>>", modality_changed)
        endpoint.trace_add("write", endpoint_changed)
        update_fields()
        ttk.Button(panel, text="Privacy & data use…",
                   command=lambda: open_about(dialog)).grid(row=7, column=0, sticky="w", pady=(10, 0))
        ttk.Button(panel, text="Keep in memory", command=save_config).grid(row=7, column=1, sticky="e", pady=(10, 0))
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

    def render_ai_result(result):
        ai_text.set(format_ai_result(result, frame_timestamp))
        update_ai_buttons()

    def poll_ai():
        nonlocal ai_worker_busy, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        nonlocal ai_worker_scope
        ai_worker_after = None
        try:
            token, result, observation, error_text = ai_results.get_nowait()
        except Empty:
            if ai_worker_busy:
                ai_worker_after = root.after(100, poll_ai)
            return
        ai_worker_busy = False
        update_ai_buttons()
        if not session.accepts_result(token):
            return
        if ai_worker_scope is None:
            clear("AI result discarded because its authorized source snapshot expired.")
            return
        request_target, request_source, request_frame, request_rect, request_source_size, request_masks, request_config = ai_worker_scope
        if not ai_result_scope_is_current(
                session, token, api, request_target, target,
                request_source, source_label, frame, request_frame,
                tuple(source_rect) if source_rect is not None else None, request_rect,
                tuple(source_size) if source_size is not None else None, request_source_size,
                tuple(vision_masks), request_masks, ai_config, request_config):
            clear("AI result discarded because foreground, source, or request scope changed.")
            return
        if error_text:
            ai_text.set("AI request failed closed: " + error_text)
            status.set("No suggestion was applied. Check configuration and the selected image.")
            return
        ai_inspection, ai_observation = result, observation
        ai_reviewed = False
        render_ai_result(result)
        if result.modality == "scope_reading":
            status.set("Read-only vision response received. Check the text and region descriptions; completeness is not guaranteed. No action was proposed or executed.")
        else:
            status.set("One model response is ready for review. No game action was executed.")

    def inspect_with_ai(purpose="signal_review"):
        nonlocal ai_worker_busy, ai_worker_token, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        nonlocal ai_worker_scope
        nonlocal reading_baseline, reading_baseline_scope
        if not authorized_source_is_current(api, target, source_label):
            clear("Foreground or selected source authorization could not be verified; scope was cleared.")
            return
        if ai_config is None:
            status.set("Configure a local or cloud model first. No request was sent.")
            return
        if frame is None or source_rect is None or source_size is None or source_label is None:
            status.set("Retain and select one authorized image region first.")
            return
        if purpose == "scope_reading" and ai_config.modality != "vision":
            status.set("Read-only general scope analysis requires explicitly configured vision mode. No provider setting was changed.")
            return
        if ai_config.modality == "vision" and not vision_scope_reviewed.get():
            status.set("Review the selected image and blacked-out exclusions, then check the one-request vision consent box.")
            return
        if ai_worker_busy:
            status.set("Wait for the current one-shot AI request to finish.")
            return
        ai_inspection = ai_observation = None
        ai_reviewed = False
        ai_text.set("")
        update_ai_buttons()
        if preview_running:
            pause_monitoring()
        token = session.generation
        request_config = ai_config
        request_frame = frame
        request_target = target
        request_source = source_label
        request_rect = tuple(source_rect)
        request_source_size = tuple(source_size)
        request_masks = tuple(vision_masks)
        scope_key = current_reading_scope_key()
        image_png = None
        context = {}
        observation = None
        preview = None

        def request_scope_is_current():
            return ai_result_scope_is_current(
                session, token, api, request_target, target,
                request_source, source_label, frame, request_frame,
                tuple(source_rect) if source_rect is not None else None, request_rect,
                tuple(source_size) if source_size is not None else None, request_source_size,
                tuple(vision_masks), request_masks, ai_config, request_config,
            )

        try:
            request_config.validate()
            if not request_scope_is_current():
                raise ValueError("Foreground or selected source authorization changed")
            with apply_exclusion_masks(request_frame, request_masks) as masked_frame:
                if purpose == "scope_reading":
                    if reading_baseline_scope != scope_key:
                        clear_reading_baseline()
                    local_summary = format_frame_change_summary(
                        summarize_frame_changes(reading_baseline, masked_frame),
                    )
                    prepared = prepare_masked_png(masked_frame, mask_applied=True)
                    image_png = prepared.png_bytes
                    preview = payload_preview(
                        image_png, {}, "vision", purpose="scope_reading",
                    )
                    analysis_text.set(local_summary)
                else:
                    observation = analyze_retained_scope(
                        masked_frame, api, request_target, source_label,
                        request_rect, source_size,
                    )
                    context = {"dx": observation.dx, "dy": observation.dy}
                    if request_config.modality == "vision":
                        prepared = prepare_masked_png(masked_frame, mask_applied=True)
                        image_png = prepared.png_bytes
                    preview = payload_preview(
                        image_png, context, request_config.modality,
                    )
        except (OSError, ValueError, MemoryError) as error:
            if not request_scope_is_current():
                clear("Foreground or selected source authorization changed; scope was cleared.")
                return
            status.set(str(error))
            return

        if not request_scope_is_current():
            clear("Foreground or selected source authorization changed; scope was cleared.")
            return

        provider_label = PROVIDER_LABELS[request_config.provider]
        if purpose == "scope_reading":
            details = (
                f"Send one masked {preview['image_size']} PNG ({preview['image_bytes']} bytes, "
                f"SHA-256 {preview['image_sha256']}) to {provider_label} at {request_config.endpoint} "
                f"using model {request_config.model}?\n\n"
                f"Source: {source_label}; selected rectangle: {request_rect}; "
                f"black exclusion masks: {len(request_masks)}.\n\n"
                "This is read-only general image interpretation. The request contains only the selected, "
                "masked image; no game offsets, filenames, window titles, app events, or input history are sent. "
                "The model may miss, misread, or omit visible information; it is not guaranteed to read everything. "
                "No action suggestion is requested or applied. A cloud key is sent only in the authentication "
                "header and is not saved to a file, log, or ZIP. There is no automatic fallback."
            )
        elif request_config.modality == "vision":
            details = (
                f"Send one masked {preview['image_size']} PNG ({preview['image_bytes']} bytes, "
                f"SHA-256 {preview['image_sha256']}) to {provider_label} at {request_config.endpoint} "
                f"using model {request_config.model}?\n\n"
                f"Source: {source_label}; selected rectangle: {request_rect}; "
                f"black exclusion masks: {len(request_masks)}; numeric context: "
                f"dx={observation.dx:.1f}, dy={observation.dy:.1f}.\n\n"
                "The request includes exactly the selected image after masks and numeric dx/dy offsets. "
                "No full desktop or input history is included. The provider/model must support image input. "
                "A cloud key is sent only in the provider's authentication header; it is not saved to a "
                "file, log, or ZIP. There is no automatic fallback."
            )
        else:
            details = (
                f"Send only this numeric JSON to {provider_label} at {request_config.endpoint} "
                f"using model {request_config.model}?\n\n"
                f"{{\"dx\": {observation.dx:.1f}, \"dy\": {observation.dy:.1f}}}\n\n"
                "No image, pixels, OCR text, UI events, or input history will be sent. "
                "This text-only request does not perform OCR or visual game-UI recognition. "
                "A cloud key is sent only in the provider's authentication header; it is not saved to a "
                "file, log, or ZIP. There is no automatic fallback."
            )
        if request_config.mode == "cloud":
            details += "\n\nThis cloud request may incur provider charges; verify the provider's current pricing before sending."
        confirmed = messagebox.askokcancel("Confirm one AI request", details, parent=root)
        if not request_scope_is_current():
            clear("Foreground, source, or request scope changed during confirmation; scope was cleared.")
            return
        if not confirmed:
            status.set("AI request cancelled. No model request was sent.")
            return

        if not request_scope_is_current():
            clear("Foreground, source, or request scope changed before sending; scope was cleared.")
            return
        if request_config.modality == "vision" and not vision_scope_reviewed.get():
            status.set("The selected scope changed during confirmation. No image was sent.")
            return

        configuration = request_config
        ai_inspection = ai_observation = None
        ai_reviewed = False
        ai_text.set("One explicitly confirmed model request is in progress…")
        ai_worker_busy = True
        ai_worker_token = token
        ai_worker_scope = (
            request_target, request_source, request_frame, request_rect,
            request_source_size, request_masks, request_config,
        )
        ai_send_gate.arm(token)
        update_ai_buttons()

        def request_once():
            try:
                if not authorized_source_is_current(api, request_target, request_source):
                    raise PermissionError("Foreground or selected source authorization changed before sending")
                result = MultimodalClient(configuration).inspect(
                    image_png, context, confirmed=True,
                    purpose=purpose,
                    authorize_send=lambda: authorize_ai_transport(
                        ai_send_gate, token, api, request_target, request_source,
                    ),
                )
                if (not session.accepts_result(token)
                        or not authorized_source_is_current(api, request_target, request_source)):
                    entry = (token, None, None, "Foreground or selected source changed; response discarded")
                    ai_results.put_nowait(entry)
                    return
                request_observation = (
                    (observation.dx, observation.dy) if observation is not None else None
                )
                entry = (token, result, request_observation, None)
            except Exception as error:
                detail = str(error) if isinstance(error, (ProviderError, PermissionError)) else "provider request did not complete"
                entry = (token, None, None, f"{type(error).__name__}: {detail}")
            try:
                ai_results.put_nowait(entry)
            except Exception:
                pass

        try:
            Thread(target=request_once, daemon=True).start()
        except RuntimeError:
            ai_send_gate.revoke()
            ai_worker_busy = False
            ai_text.set("AI request could not be started. No suggestion was applied.")
            update_ai_buttons()
            return
        if purpose == "scope_reading":
            if reading_baseline is not None:
                reading_baseline.close()
            reading_baseline = request_frame.copy()
            reading_baseline_scope = scope_key
        if request_config.modality == "vision":
            vision_scope_reviewed.set(False)
        ai_worker_after = root.after(100, poll_ai)

    def review_ai(accepted):
        nonlocal model, model_source, model_source_category, ai_reviewed, review_examples
        if not authorized_source_is_current(api, target, source_label):
            clear("Foreground or selected source authorization changed; scope was cleared.")
            return
        if ai_reviewed:
            status.set("This suggestion was already reviewed.")
            return
        review_inspection = ai_inspection
        review_suggestion = getattr(review_inspection, "suggestion", None)
        if review_suggestion is None or review_suggestion.action is None:
            status.set("There is no confident action suggestion to review.")
            return
        review_generation = session.generation
        review_observation = ai_observation
        review_frame = frame
        review_target = target
        review_source = source_label
        review_rect = tuple(source_rect) if source_rect is not None else None
        review_source_size = tuple(source_size) if source_size is not None else None
        review_masks = tuple(vision_masks)
        review_config = ai_config
        if not ai_result_scope_is_current(
                session, review_generation, api, review_target, target,
                review_source, source_label, frame, review_frame,
                tuple(source_rect) if source_rect is not None else None, review_rect,
                tuple(source_size) if source_size is not None else None, review_source_size,
                tuple(vision_masks), review_masks, ai_config, review_config):
            clear("Foreground, source, or request scope is no longer current; scope was cleared.")
            return
        reason = simpledialog.askstring(
            "Review AI suggestion",
            "State why you accept (required) or reject (optional); up to 500 characters.",
            parent=root,
        )
        if not ai_result_scope_is_current(
                session, review_generation, api, review_target, target,
                review_source, source_label, frame, review_frame,
                tuple(source_rect) if source_rect is not None else None, review_rect,
                tuple(source_size) if source_size is not None else None, review_source_size,
                tuple(vision_masks), review_masks, ai_config, review_config):
            clear("Foreground, source, or request scope changed during review; scope was cleared.")
            return
        if not review_context_is_current(
                session, review_generation, review_inspection, review_suggestion,
                review_observation, review_frame, review_target,
                ai_inspection, ai_observation, frame, target):
            status.set("The selected scope or suggestion changed while the review dialog was open. No decision was applied.")
            return
        if reason is None:
            return
        reason = reason.strip()
        if len(reason) > 500:
            status.set("Review reason must be 500 characters or fewer.")
            return
        if accepted and not reason:
            status.set("Enter a reason before accepting the suggestion.")
            return
        if target is not None and api.identify(target.handle) != target:
            invalidate_analysis()
            status.set("The target window changed while the review dialog was open. No decision was applied.")
            return
        try:
            training_label_added = False
            if accepted:
                if model is None:
                    model = PlayStyle()
                if not can_append_reviewed_ai_example(model, review_examples):
                    status.set(
                        "Suggestion review was recorded, but the training label was not added. "
                        "The reviewed row limit or sample mapping was reached; export or remove a row first."
                    )
                    append_log_event(
                        "AI review: user accepted the suggestion, but the application-level "
                        "sample capacity/provenance preflight prevented a training change."
                    )
                else:
                    had_frozen_model = model.ready
                    previous_count = model.sample_count
                    trained = add_accepted_action_label(
                        model, review_suggestion, review_observation[0], review_observation[1],
                        accepted=True,
                    )
                    not_added = (accepted_label_not_added(had_frozen_model, trained)
                                 or model.sample_count == previous_count)
                    training_label_added = not not_added
                    if not_added:
                        status.set(
                            "Suggestion accepted for review, but the label would invalidate the frozen model. "
                            "No sample was added; the existing model was kept."
                        )
                        append_log_event(
                            "AI review: user accepted the suggestion, but its training label "
                            "was not added because it would invalidate the frozen model."
                        )
                    else:
                        review_examples = append_reviewed_ai_example(
                            review_examples, model.recorded_samples()[-1],
                        )
                        model_source_category = aggregate_source_categories(
                            item.source_category for item in review_examples
                        )
                        model_source = "AI-assisted in-memory update; export to persist"
                        apply_selected_imitation_policy()
                        render_review_examples()
                        session.result = None
                        analysis_text.set("")
                        refresh_learning_summary()
                        if trained:
                            status.set(f"Accepted one labeled sample; local model now has {model.sample_count} samples.")
                        else:
                            status.set(f"Accepted one label ({model.sample_count} collected); more varied labels are needed to train.")
            else:
                status.set("Suggestion rejected. The model and training samples were not changed.")
            ai_reviews.record(
                review_suggestion, accepted, reason,
                ai_config.mode if ai_config else "local",
                ai_config.model if ai_config else "unknown",
                ai_config.provider if ai_config else "custom",
                training_label_added=training_label_added,
            )
            ai_reviewed = True
            update_ai_buttons()
        except (OSError, ValueError, RuntimeError) as error:
            status.set("Review could not be applied: " + str(error))

    def export_selected():
        nonlocal model_source
        from pathlib import Path
        wants_package = export_training.get() or export_model.get()
        wants_log = export_log.get()
        if not wants_package and not wants_log:
            status.set("Select at least one export type.")
            return
        if wants_package and (model is None or not model.ready):
            status.set("Learning data and the KNN model share one ZIP; load a model or accept enough varied labels first.")
            return
        if wants_package and imitation_strategy.get() == "Temporal" and temporal_policy is None:
            status.set("Temporal remains selected but unavailable. No KNN fallback package was prepared.")
            return
        if wants_log and not (log_lines or ai_reviews.records):
            status.set("There is no monitor or AI review activity to export.")
            return

        package_path = None
        log_path = None
        if wants_package:
            selected = filedialog.asksaveasfilename(
                parent=root, title="Export Signal Catch learning data and model",
                filetypes=[("Signal Catch learning ZIP", "*.zip")],
                defaultextension=".zip", confirmoverwrite=False,
            )
            if not selected:
                return
            package_path = Path(selected)
        if wants_log:
            selected = filedialog.asksaveasfilename(
                parent=root, title="Export monitor operation and review log",
                filetypes=[("JSON", "*.json")], defaultextension=".json",
                confirmoverwrite=False,
            )
            if not selected:
                return
            log_path = Path(selected)
        requested_paths = [path.resolve() for path in (package_path, log_path) if path is not None]
        if len(set(requested_paths)) != len(requested_paths):
            status.set("Choose separate paths for the ZIP and JSON log.")
            return
        if any(path.exists() for path in requested_paths):
            status.set("An export path already exists. Choose new names; existing files were preserved.")
            return

        package_plan = None
        if package_path is not None:
            try:
                sample_sources = tuple(item.source_category for item in review_examples)
                if len(sample_sources) != model.sample_count:
                    raise ValueError("Reviewed sample provenance no longer matches the model rows")
                category = aggregate_source_categories(sample_sources)
                if imitation_strategy.get() == "Temporal":
                    temporal_indices = tuple(
                        index for index, item in enumerate(review_examples)
                        if item.temporal_order is not None
                    )
                    package_plan = prepare_package_preview(
                        model, source_category=category,
                        consent_scope="this_local_export_only",
                        temporal_policy=temporal_policy, sample_sources=sample_sources,
                        temporal_indices=temporal_indices,
                    )
                elif any(source == "reviewed_ai_annotation" for source in sample_sources):
                    package_plan = prepare_package_preview(
                        model, source_category=category,
                        consent_scope="this_local_export_only",
                        sample_sources=sample_sources, temporal_indices=(),
                    )
                else:
                    package_plan = prepare_package_preview(
                        model, source_category=category,
                        consent_scope="this_local_export_only",
                    )
                review_text = format_package_preview(package_plan)
            except (OSError, ValueError, RuntimeError) as error:
                status.set("Learning ZIP preview failed; no files were saved: " + str(error))
                return
            if log_path is not None:
                review_text += (
                    "\n\nA separate JSON log is also selected. It may contain timestamps, "
                    "status, selected rectangle coordinates, model names, and user or AI review "
                    "reasons. Inspect it before sharing; it is not part of the learning ZIP."
                )
        elif log_path is not None:
            review_text = (
                "Save a separate local JSON operation/review log? It may contain timestamps, "
                "status, selected rectangle coordinates, model names, and user or AI review "
                "reasons. Inspect it before sharing. No screenshot or API key is included."
            )
        if not messagebox.askokcancel(
                "Review local export", review_text, parent=root):
            status.set("Export cancelled. No files were saved.")
            return

        saved = []
        try:
            if package_path is not None:
                save_package_preview(package_plan, package_path)
                model_source = str(package_path.resolve())
                record_recent_project(model_source, model.sample_count)
                saved.append("learning ZIP")
            if log_path is not None:
                save_monitor_log(log_path, log_lines, ai_reviews.records)
                saved.append("operation log")
            status.set("Saved new " + " and ".join(saved) + "; no screenshots or credentials were included.")
        except FileExistsError:
            status.set("An export path already exists; existing files were preserved.")
        except (OSError, ValueError, RuntimeError):
            detail = " Previously saved: " + ", ".join(saved) + "." if saved else ""
            status.set("Export failed; in-memory data remains available." + detail)
        update_ai_buttons()

    def check():
        if active_page not in ("monitor", "ai_assist"):
            return
        if target is not None or frame is not None:
            if not authorized_source_is_current(api, target, source_label):
                clear("ShadowPlayer lost foreground focus or the selected source changed; scope was cleared.")

    scope_check_loop = ScopeCheckLoop(
        root.after, root.after_cancel,
        lambda: active_page in ("monitor", "ai_assist"), check,
    )

    def game_policy_changed(updated, reason):
        nonlocal model, model_source, model_source_category
        nonlocal temporal_policy, temporal_runtime_policy, review_examples
        model = updated
        if reason == "teach_reset":
            model_source = None
            model_source_category = "unknown"
            temporal_policy = None
            temporal_runtime_policy = None
            review_examples = ()
            render_review_examples()
        elif reason == "teach_trained":
            model_source = "Unsaved in-app Teach demonstration"
        apply_selected_imitation_policy()
        update_imitation_strategy_controls()
        refresh_learning_summary()
        update_ai_buttons()

    def game_quality_changed(summary):
        model.teach_quality = summary
        refresh_learning_summary()

    def region():
        if __package__:
            from .region_preview import select_region
        else:
            from region_preview import select_region

        def receive(image, area):
            nonlocal frame, target, source_label, source_rect, source_size, crop_mode, frame_timestamp
            frame = image
            frame_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            target = None
            source_label = "Primary display selection"
            source_rect = area
            source_size = (root.winfo_screenwidth(), root.winfo_screenheight())
            crop_mode = False
            show()
            status.set(f"Primary display {area}. Select a 480x300 crop, then analyze the retained image.")
            update_monitor_buttons()

        clear()
        picker.set("")
        select_region(root, api, receive, status)

    if region_enabled and not ui_test_screen2:
        ttk.Button(toolbar_top, text="Allow one screen region…", command=region).pack(side="left", padx=4)
        ttk.Label(toolbar_top, text="A selected region can contain overlapping windows.").pack(side="left", padx=4)
    for label, command in (("Mask next drag", begin_mask_selection),
                           ("Stop and re-select to clear masks", clear_exclusion_masks),
                           ("Select 480x300 crop", select_fixed_crop),
                           ("Analyze Signal Catch", analyze)):
        ttk.Button(toolbar_top, text=label, command=command).pack(side="left", padx=4)
    for label, command in (("Apply x/y crop", select_crop_offsets),
                           ("Load local learning ZIP…", load_model), ("Clear (Esc)", clear)):
        ttk.Button(toolbar_bottom, text=label, command=command).pack(side="left", padx=4)
    teach_controller = create_embedded_play(
        feature_page_content["teach"], model, embedded_mode="Teach",
        policy_changed=game_policy_changed,
        quality_changed=game_quality_changed,
        demonstration_changed=game_demonstration_changed,
    )
    imitate_controller = create_embedded_play(
        feature_page_content["imitate"], model, embedded_mode="Imitation",
        policy_changed=game_policy_changed,
    )
    for selection_var in (export_training, export_model, export_log):
        selection_var.trace_add("write", lambda *_args: update_export_button())
    update_ai_buttons()
    update_monitor_buttons()
    picker.bind("<<ComboboxSelected>>", lambda _: clear("Select Allow selected window to preview it."))
    canvas.bind("<ButtonPress-1>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", finish)
    canvas.bind("<Motion>", drag)
    def handle_escape(_event=None):
        if active_page == "teach" and teach_controller is not None:
            teach_controller.stop("Teach stopped with Esc; in-app observation memory was cleared.")
        elif active_page == "imitate" and imitate_controller is not None:
            imitate_controller.stop("Imitate stopped with Esc; in-app observation memory was cleared.")
        elif active_page in ("monitor", "ai_assist"):
            clear("Escape stopped preview and cleared the selected scope.")
        return "break"

    def close_app(skip_unsaved=False):
        if not skip_unsaved and not workspace_panel.confirm_pending_changes():
            return
        scope_check_loop.stop()
        if teach_controller is not None:
            teach_controller.stop("Application closed; Teach session stopped.")
        if imitate_controller is not None:
            imitate_controller.stop("Application closed; Imitate session stopped.")
        clear("Application closed.")
        root.destroy()

    root.bind("<Escape>", handle_escape)
    root.bind("<FocusOut>", handle_focus_loss)
    root.protocol("WM_DELETE_WINDOW", close_app)
    show_home_section("overview")
    show_home_panel()
    show_page("home")
    if ui_test_screen2:
        root.update_idletasks()
        root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
