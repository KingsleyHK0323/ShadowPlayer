"""Fail-closed authorization for one selected-window direction tap.

This module performs no operating-system calls. A platform adapter is injected
by the application, and the action is always a fixed direction key pair.
OpenAI-Codex
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Protocol

from .window_geometry import WindowGeometry


MAX_MASKS = 64
MAX_PENDING_REQUESTS = 64
REQUEST_LIFETIME_SECONDS = 10.0
PERMIT_LIFETIME_SECONDS = 2.0
MAX_CAPTURE_AGE_SECONDS = 10.0


class Direction(str, Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


class OutcomeStatus(str, Enum):
    REJECTED = "rejected"
    QUEUED = "queued"
    UNKNOWN = "unknown"


class OutcomeCode(str, Enum):
    CANCELLED = "cancelled"
    INVALID_CONTEXT = "invalid_context"
    EXPIRED = "expired"
    REPLAYED = "replayed"
    BUSY = "busy"
    APP_NOT_FOREGROUND = "app_not_foreground"
    TARGET_CHANGED = "target_changed"
    FOCUS_DENIED = "focus_denied"
    TARGET_NOT_FOREGROUND = "target_not_foreground"
    REGION_OBSCURED = "region_obscured"
    CONTEXT_CHANGED = "context_changed"
    API_FAILED = "api_failed"
    PARTIAL_ACTION = "partial_action"
    QUEUED_TO_TARGET = "queued_to_target"
    QUEUED_UNVERIFIED = "queued_unverified"


@dataclass(frozen=True, slots=True, repr=False)
class WindowIdentitySnapshot:
    handle: int
    pid: int
    thread: int
    title: str
    kind: str
    client_size: tuple[int, int]
    geometry: WindowGeometry

    def __post_init__(self) -> None:
        for name in ("handle", "pid", "thread"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.title) is not str or not self.title or len(self.title) > 512 or "\x00" in self.title:
            raise ValueError("title is not a supported window identity field")
        if type(self.kind) is not str or not self.kind or len(self.kind) > 256 or "\x00" in self.kind:
            raise ValueError("kind is not a supported window identity field")
        size = _pair(self.client_size, "client_size", positive=True)
        if size[0] > 8192 or size[1] > 8192 or size[0] * size[1] > 16_777_216:
            raise ValueError("client_size exceeds the supported window bound")
        if type(self.geometry) is not WindowGeometry or self.geometry.client_size != size:
            raise ValueError("geometry must match the selected client area")
        object.__setattr__(self, "client_size", size)

    @classmethod
    def from_selected_target(cls, target: object) -> WindowIdentitySnapshot:
        try:
            return cls(
                handle=target.handle,
                pid=target.pid,
                thread=target.thread,
                title=target.title,
                kind=target.kind,
                client_size=tuple(target.size),
                geometry=target.geometry,
            )
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError("The selected window identity is incomplete") from error


@dataclass(frozen=True, slots=True, repr=False)
class WindowActionContext:
    """Immutable selected-window scope bound to a recent paused frame.

    ``captured_at`` must use the same monotonic clock as ``WindowActionGate``.
    """

    target: WindowIdentitySnapshot
    application_pid: int
    source_rect: tuple[int, int, int, int]
    masks: tuple[tuple[int, int, int, int], ...]
    scope_generation: int
    frame_id: int
    direction: Direction
    captured_at: float

    def __post_init__(self) -> None:
        if type(self.target) is not WindowIdentitySnapshot:
            raise ValueError("A verified selected window is required")
        if type(self.application_pid) is not int or self.application_pid <= 0:
            raise ValueError("application_pid must be a positive integer")
        if self.target.pid == self.application_pid:
            raise ValueError("The application cannot be its own selected target")
        scope = _rect(self.source_rect, "source_rect")
        width, height = self.target.client_size
        if not (0 <= scope[0] < scope[2] <= width and 0 <= scope[1] < scope[3] <= height):
            raise ValueError("source_rect must remain inside the selected client area")
        if type(self.masks) not in (tuple, list) or len(self.masks) > MAX_MASKS:
            raise ValueError("masks must be a bounded sequence")
        masks = tuple(_rect(mask, f"masks[{index}]") for index, mask in enumerate(self.masks))
        for mask in masks:
            if not (0 <= mask[0] < mask[2] <= width and 0 <= mask[1] < mask[3] <= height):
                raise ValueError("Every mask must remain inside the selected client area")
        if not _has_visible_area(scope, masks):
            raise ValueError("The authorized region is fully masked")
        for name in ("scope_generation", "frame_id"):
            value = getattr(self, name)
            if type(value) is not int or not 0 < value < 2**63:
                raise ValueError(f"{name} must be a positive generation value")
        if type(self.direction) is not Direction:
            raise ValueError("Choose one explicit direction")
        captured_at = _finite_time(self.captured_at, "captured_at")
        object.__setattr__(self, "source_rect", scope)
        object.__setattr__(self, "masks", masks)
        object.__setattr__(self, "captured_at", captured_at)

    @property
    def frame_key(self) -> tuple[WindowIdentitySnapshot, int, int]:
        return self.target, self.scope_generation, self.frame_id


class _PermitToken:
    __slots__ = ()


@dataclass(frozen=True, slots=True, repr=False)
class WindowActionRequest:
    context: WindowActionContext
    created_at: float
    expires_at: float
    _gate_token: object = field(compare=False, hash=False)
    _request_token: object = field(compare=False, hash=False)


class SingleUsePermit:
    __slots__ = ("_gate_token", "_request_token", "_context", "_issued_at", "_expires_at", "_used")

    def __init__(self, gate_token, request_token, context, issued_at, expires_at, token) -> None:
        if token is not _PermitToken:
            raise TypeError("Permits are issued only by WindowActionGate.confirm")
        self._gate_token = gate_token
        self._request_token = request_token
        self._context = context
        self._issued_at = issued_at
        self._expires_at = expires_at
        self._used = False

    def __repr__(self) -> str:
        return "<SingleUsePermit redacted>"


@dataclass(frozen=True, slots=True)
class DispatchOutcome:
    status: OutcomeStatus
    code: OutcomeCode


class _WindowActionPort(Protocol):
    def _application_is_foreground(self, application_pid: int) -> bool: ...
    def _target_is_current(self, target: WindowIdentitySnapshot) -> bool: ...
    def _target_scope_is_uncovered(
        self, target: WindowIdentitySnapshot, source_rect: tuple[int, int, int, int],
    ) -> bool: ...
    def _request_target_foreground(self, target: WindowIdentitySnapshot) -> bool: ...
    def _target_is_foreground(self, target: WindowIdentitySnapshot) -> bool: ...
    def _post_direction(self, target: WindowIdentitySnapshot, direction: Direction, pressed: bool) -> bool: ...


class WindowActionGate:
    """Issue and consume one foreground handoff for one current frame."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        if not callable(clock):
            raise TypeError("clock must be callable")
        self._clock = clock
        self._gate_token = object()
        self._lock = threading.Lock()
        self._dispatch_lock = threading.Lock()
        self._requests: dict[object, WindowActionRequest] = {}
        self._confirmed: set[object] = set()
        self._latest_generation = 0
        self._latest_frame_id = 0
        self._latest_frame_used = False

    def prepare(self, context: WindowActionContext) -> WindowActionRequest:
        if type(context) is not WindowActionContext:
            raise ValueError("A validated current action context is required")
        now = _finite_time(self._clock(), "clock")
        if not _capture_is_fresh(context.captured_at, now):
            raise ValueError("The selected frame is too old or has a future timestamp")
        with self._lock:
            if len(self._requests) >= MAX_PENDING_REQUESTS:
                self._requests.clear()
                self._confirmed.clear()
            expires_at = min(
                now + REQUEST_LIFETIME_SECONDS,
                context.captured_at + MAX_CAPTURE_AGE_SECONDS,
            )
            if not math.isfinite(expires_at) or expires_at <= now:
                raise ValueError("The action expiry is outside the supported clock range")
            request = WindowActionRequest(
                context=context,
                created_at=now,
                expires_at=expires_at,
                _gate_token=self._gate_token,
                _request_token=object(),
            )
            self._requests[request._request_token] = request
            return request

    def is_context_fresh(self, context: WindowActionContext) -> bool:
        """Return whether a validated frame can still receive a prompt."""
        if type(context) is not WindowActionContext:
            return False
        try:
            now = _finite_time(self._clock(), "clock")
            return (
                _capture_is_fresh(context.captured_at, now)
                and context.captured_at + MAX_CAPTURE_AGE_SECONDS > now
            )
        except (TypeError, ValueError, OverflowError):
            return False

    def confirm(self, request: WindowActionRequest, confirmed: bool) -> SingleUsePermit | None:
        if type(request) is not WindowActionRequest or type(confirmed) is not bool:
            return None
        with self._lock:
            if (request._gate_token is not self._gate_token
                    or self._requests.get(request._request_token) is not request
                    or request._request_token in self._confirmed):
                return None
            self._confirmed.add(request._request_token)
            if confirmed is not True:
                self._forget_request_locked(request)
                return None
            try:
                now = _finite_time(self._clock(), "clock")
            except (TypeError, ValueError, OverflowError):
                self._forget_request_locked(request)
                return None
            if (now < request.created_at or now >= request.expires_at
                    or not _capture_is_fresh(request.context.captured_at, now)):
                self._forget_request_locked(request)
                return None
            permit = SingleUsePermit(
                self._gate_token,
                request._request_token,
                request.context,
                now,
                now + PERMIT_LIFETIME_SECONDS,
                _PermitToken,
            )
            return permit

    def cancel(self, request: WindowActionRequest) -> bool:
        """Invalidate one pending request without issuing a permit."""
        if type(request) is not WindowActionRequest or request._gate_token is not self._gate_token:
            return False
        with self._lock:
            if self._requests.get(request._request_token) is not request:
                return False
            self._forget_request_locked(request)
            return True

    def attempt(
        self,
        request: WindowActionRequest,
        permit: SingleUsePermit,
        port: _WindowActionPort,
        *,
        current_context: Callable[[], WindowActionContext | None],
    ) -> DispatchOutcome:
        if type(request) is not WindowActionRequest or type(permit) is not SingleUsePermit:
            return _rejected(OutcomeCode.INVALID_CONTEXT)
        if not callable(current_context):
            return _rejected(OutcomeCode.INVALID_CONTEXT)
        if not self._dispatch_lock.acquire(blocking=False):
            self._consume_permit(permit)
            return _rejected(OutcomeCode.BUSY)
        try:
            return self._attempt_locked(request, permit, port, current_context)
        finally:
            self._dispatch_lock.release()

    def _attempt_locked(self, request, permit, port, current_context) -> DispatchOutcome:
        if not self._consume_permit(permit):
            return _rejected(OutcomeCode.REPLAYED)
        if (permit._gate_token is not self._gate_token
                or request._gate_token is not self._gate_token
                or permit._request_token is not request._request_token
                or permit._context is not request.context
                or self._requests.get(request._request_token) is not request):
            self._forget_request(request)
            return _rejected(OutcomeCode.INVALID_CONTEXT)
        with self._lock:
            generation = request.context.scope_generation
            frame_id = request.context.frame_id
            if generation < self._latest_generation:
                self._forget_request_locked(request)
                return _rejected(OutcomeCode.REPLAYED)
            if generation > self._latest_generation:
                self._latest_generation = generation
                self._latest_frame_id = 0
                self._latest_frame_used = False
            if frame_id < self._latest_frame_id:
                self._forget_request_locked(request)
                return _rejected(OutcomeCode.REPLAYED)
            if frame_id > self._latest_frame_id:
                self._latest_frame_id = frame_id
                self._latest_frame_used = False
            if self._latest_frame_used:
                self._forget_request_locked(request)
                return _rejected(OutcomeCode.REPLAYED)
            self._latest_frame_used = True
            self._forget_request_locked(request)

        context = request.context
        try:
            if not self._is_live(request, permit, context, current_context):
                return _rejected(OutcomeCode.EXPIRED)
            if current_context() != context:
                return _rejected(OutcomeCode.CONTEXT_CHANGED)
            if port._application_is_foreground(context.application_pid) is not True:
                return _rejected(OutcomeCode.APP_NOT_FOREGROUND)
            if port._target_is_current(context.target) is not True:
                return _rejected(OutcomeCode.TARGET_CHANGED)
            if not self._is_live(request, permit, context, current_context):
                return _rejected(OutcomeCode.EXPIRED)
            if port._request_target_foreground(context.target) is not True:
                return _rejected(OutcomeCode.FOCUS_DENIED)
            if (not self._is_live(request, permit, context, current_context)
                    or current_context() != context):
                return _rejected(OutcomeCode.CONTEXT_CHANGED)
            if port._target_is_foreground(context.target) is not True:
                return _rejected(OutcomeCode.TARGET_NOT_FOREGROUND)
            if port._target_is_current(context.target) is not True:
                return _rejected(OutcomeCode.TARGET_CHANGED)
            if port._target_scope_is_uncovered(context.target, context.source_rect) is not True:
                return _rejected(OutcomeCode.REGION_OBSCURED)
            if not self._is_live(request, permit, context, current_context):
                return _rejected(OutcomeCode.EXPIRED)
            if port._target_is_foreground(context.target) is not True:
                return _rejected(OutcomeCode.TARGET_NOT_FOREGROUND)
            if port._target_is_current(context.target) is not True:
                return _rejected(OutcomeCode.TARGET_CHANGED)
            if not self._is_live(request, permit, context, current_context):
                return _rejected(OutcomeCode.EXPIRED)
        except Exception:
            return _rejected(OutcomeCode.API_FAILED)

        try:
            down_queued = port._post_direction(context.target, context.direction, True)
        except Exception:
            return _unknown(OutcomeCode.PARTIAL_ACTION)
        if down_queued is not True:
            return _rejected(OutcomeCode.API_FAILED)

        try:
            identity_current = port._target_is_current(context.target) is True
        except Exception:
            identity_current = False
        if not identity_current:
            return _unknown(OutcomeCode.PARTIAL_ACTION)

        # A key-up is the release half of this same tap and remains bound to the
        # identical HWND. It is the only message allowed after a focus change.
        try:
            up_queued = port._post_direction(context.target, context.direction, False)
        except Exception:
            return _unknown(OutcomeCode.PARTIAL_ACTION)
        if up_queued is not True:
            return _unknown(OutcomeCode.PARTIAL_ACTION)

        try:
            if (not self._is_live(request, permit, context, current_context)
                    or current_context() != context
                    or port._target_is_current(context.target) is not True
                    or port._target_is_foreground(context.target) is not True
                    or port._target_scope_is_uncovered(context.target, context.source_rect) is not True):
                return _unknown(OutcomeCode.QUEUED_UNVERIFIED)
        except Exception:
            return _unknown(OutcomeCode.QUEUED_UNVERIFIED)
        return DispatchOutcome(OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET)

    def _is_live(self, request, permit, context, current_context) -> bool:
        try:
            now = _finite_time(self._clock(), "clock")
            return (
                now >= request.created_at
                and now < request.expires_at
                and now >= permit._issued_at
                and now < permit._expires_at
                and _capture_is_fresh(context.captured_at, now)
                and current_context() == context
            )
        except Exception:
            return False

    def _consume_permit(self, permit) -> bool:
        if type(permit) is not SingleUsePermit:
            return False
        with self._lock:
            if permit._used:
                return False
            permit._used = True
            return True

    def _forget_request(self, request) -> None:
        with self._lock:
            self._forget_request_locked(request)

    def _forget_request_locked(self, request) -> None:
        self._requests.pop(request._request_token, None)
        self._confirmed.discard(request._request_token)


def _rejected(code: OutcomeCode) -> DispatchOutcome:
    return DispatchOutcome(OutcomeStatus.REJECTED, code)


def _unknown(code: OutcomeCode) -> DispatchOutcome:
    return DispatchOutcome(OutcomeStatus.UNKNOWN, code)


def _finite_time(value, name: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be finite")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be finite") from error
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{name} must be finite")
    return result


def _capture_is_fresh(captured_at: float, now: float) -> bool:
    return captured_at <= now and now - captured_at <= MAX_CAPTURE_AGE_SECONDS


def _pair(value, name: str, *, positive: bool = False) -> tuple[int, int]:
    if type(value) not in (tuple, list) or len(value) != 2:
        raise ValueError(f"{name} must contain two integers")
    result = tuple(value)
    if any(type(item) is not int for item in result):
        raise ValueError(f"{name} must contain two integers")
    if positive and any(item <= 0 for item in result):
        raise ValueError(f"{name} must contain positive integers")
    return result


def _rect(value, name: str) -> tuple[int, int, int, int]:
    if type(value) not in (tuple, list) or len(value) != 4:
        raise ValueError(f"{name} must contain four integers")
    result = tuple(value)
    if any(type(item) is not int for item in result):
        raise ValueError(f"{name} must contain four integers")
    if result[0] >= result[2] or result[1] >= result[3]:
        raise ValueError(f"{name} must have positive half-open area")
    return result


def _has_visible_area(scope: tuple[int, int, int, int], masks: tuple[tuple[int, int, int, int], ...]) -> bool:
    left, top, right, bottom = scope
    clipped = tuple(
        (max(left, x1), max(top, y1), min(right, x2), min(bottom, y2))
        for x1, y1, x2, y2 in masks
        if max(left, x1) < min(right, x2) and max(top, y1) < min(bottom, y2)
    )
    x_edges = sorted({left, right, *(edge for rect in clipped for edge in (rect[0], rect[2]))})
    covered = 0
    for x1, x2 in zip(x_edges, x_edges[1:]):
        intervals = sorted(
            (rect[1], rect[3]) for rect in clipped if rect[0] <= x1 and rect[2] >= x2
        )
        merged = []
        for y1, y2 in intervals:
            if not merged or y1 > merged[-1][1]:
                merged.append([y1, y2])
            else:
                merged[-1][1] = max(merged[-1][1], y2)
        covered += (x2 - x1) * sum(y2 - y1 for y1, y2 in merged)
    return covered < (right - left) * (bottom - top)
