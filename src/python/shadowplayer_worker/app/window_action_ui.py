"""Tk-free state and confirmation coordinator for one selected-window action.

The host UI owns the visible buttons and confirmation dialog. This module
validates their callbacks and never performs an action before explicit
confirmation.
OpenAI-Codex
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable

from ..devices.window_action import (
    Direction,
    DispatchOutcome,
    OutcomeCode,
    OutcomeStatus,
    SingleUsePermit,
    WindowActionContext,
    WindowActionGate,
    WindowActionRequest,
)


@dataclass(frozen=True, slots=True, repr=False)
class KeyboardDirectionSuggestion:
    """A caller-supplied view of one current keyboard prediction.

    ``token`` must be a unique in-memory object for this exact prediction. The
    action value is the signed keyboard direction from the teaching model.
    """

    status: object
    action_source: object
    action_reason: object
    action_support_count: object
    action: object
    token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class DirectionPanelState:
    manual_directions: tuple[Direction, ...]
    suggested_direction: Direction | None
    suggestion_enabled: bool
    pending: bool
    hint: str


@dataclass(frozen=True, slots=True, repr=False)
class DirectionConfirmation:
    direction: Direction
    target_label: str
    confirmation_text: str
    default_button: str
    _request: WindowActionRequest = field(repr=False, compare=False)
    _suggestion: KeyboardDirectionSuggestion | None = field(
        repr=False, compare=False, default=None,
    )


class OneDirectionActionPanel:
    """UI-thread-only coordinator for manual or one approved model direction.

    ``context_provider`` is called on the creating UI thread. The same callback
    is called during preflight and by ``WindowActionGate.attempt`` so stale
    frames, changed targets, masks, scope generations, or expiry stop the handoff.
    """

    def __init__(
        self,
        gate: WindowActionGate,
        adapter,
        *,
        context_provider: Callable[[Direction], WindowActionContext | None],
        keyboard_suggestion_provider: Callable[[], KeyboardDirectionSuggestion | None],
        revoke_capabilities: Callable[[WindowActionContext | None], bool],
        clear_observation: Callable[[], bool],
    ) -> None:
        if type(gate) is not WindowActionGate:
            raise TypeError("A WindowActionGate is required")
        for name, callback in (
            ("context_provider", context_provider),
            ("keyboard_suggestion_provider", keyboard_suggestion_provider),
            ("revoke_capabilities", revoke_capabilities),
            ("clear_observation", clear_observation),
        ):
            if not callable(callback):
                raise TypeError(f"{name} must be callable")
        for name in (
            "_application_is_foreground", "_target_is_current",
            "_target_scope_is_uncovered", "_request_target_foreground",
            "_target_is_foreground", "_post_direction",
        ):
            if not callable(getattr(adapter, name, None)):
                raise TypeError("A selected-window action adapter is required")
        self._gate = gate
        self._adapter = adapter
        self._context_provider = context_provider
        self._keyboard_suggestion_provider = keyboard_suggestion_provider
        self._revoke_capabilities = revoke_capabilities
        self._clear_observation = clear_observation
        self._owner_thread = threading.get_ident()
        self._epoch = 0
        self._pending: DirectionConfirmation | None = None
        self._active: DirectionConfirmation | None = None
        self._busy = False
        self._blocked_frame_key = None
        self.last_message = "Choose one direction while a current frame is paused."

    def state(self) -> DirectionPanelState:
        if not self._on_owner_thread():
            return DirectionPanelState((), None, False, self._busy, "Use the action panel on its UI thread.")
        suggestion = self._read_suggestion()
        direction = _suggestion_direction(suggestion)
        pending = self._pending is not None or self._busy
        frame_ready = not pending and self._context_is_available()
        if pending:
            hint = "Confirm or cancel the current direction before choosing another."
        elif not frame_ready:
            hint = "Pause a current authorized frame before choosing a direction."
        else:
            hint = "Choose one direction for the selected window. The action is attempted once."
        return DirectionPanelState(
            tuple(Direction) if frame_ready else (),
            direction,
            direction is not None and frame_ready,
            pending,
            hint,
        )

    def prepare_manual(self, direction: Direction) -> DirectionConfirmation | None:
        if not self._on_owner_thread():
            return None
        if type(direction) is not Direction:
            self.last_message = "Choose one of the four visible directions."
            return None
        return self._prepare(direction, None)

    def prepare_keyboard_suggestion(self) -> DirectionConfirmation | None:
        if not self._on_owner_thread():
            return None
        if self._busy or self._pending is not None:
            self.last_message = "The current action must finish before another suggestion can be reviewed."
            return None
        suggestion = self._read_suggestion()
        direction = _suggestion_direction(suggestion)
        if direction is None:
            self.last_message = "No supported keyboard direction is available for this frame."
            return None
        return self._prepare(direction, suggestion)

    def confirm(self, prompt: DirectionConfirmation, confirmed: bool) -> DispatchOutcome:
        if not self._on_owner_thread():
            return _rejected(OutcomeCode.BUSY)
        if self._busy:
            return _rejected(OutcomeCode.BUSY)
        if type(prompt) is not DirectionConfirmation or prompt is not self._pending:
            self.last_message = "This direction prompt is no longer current."
            return _rejected(OutcomeCode.CONTEXT_CHANGED)

        request = prompt._request
        context = request.context
        self._busy = True
        self._pending = None
        self._active = prompt
        action_epoch = self._epoch
        permit: SingleUsePermit | None = None
        revoke_called = False
        outcome = _rejected(OutcomeCode.CANCELLED)
        try:
            if confirmed is not True:
                self._gate.cancel(request)
                self.last_message = "The direction was cancelled and no key message was sent."
            elif not self._prompt_is_current(prompt, action_epoch):
                self._gate.cancel(request)
                outcome = _rejected(OutcomeCode.CONTEXT_CHANGED)
                self.last_message = "The selection or paused frame changed. Review it again before continuing."
            else:
                permit = self._gate.confirm(request, True)
                if permit is None:
                    outcome = _rejected(OutcomeCode.EXPIRED)
                    self.last_message = "The paused frame or confirmation expired. Review a current frame."
                elif self._epoch != action_epoch:
                    self._gate.cancel(request)
                    outcome = _rejected(OutcomeCode.CONTEXT_CHANGED)
                    self.last_message = "The action was cancelled because the selection changed."
                else:
                    revoke_called = True
                    if self._revoke_capabilities(context) is not True:
                        self._gate.cancel(request)
                        outcome = _rejected(OutcomeCode.API_FAILED)
                        self.last_message = "The existing capture or AI access could not be stopped. No direction was sent."
                    elif (self._epoch != action_epoch
                            or self._context_for_active(prompt, action_epoch) != context):
                        self._gate.cancel(request)
                        outcome = _rejected(OutcomeCode.CONTEXT_CHANGED)
                        self.last_message = "The selection changed before the action. No direction was sent."
                    else:
                        outcome = self._gate.attempt(
                            request,
                            permit,
                            self._adapter,
                            current_context=lambda: self._context_for_active(prompt, action_epoch),
                        )
                        self.last_message = describe_action_outcome(outcome)
        except Exception:
            self._gate.cancel(request)
            outcome = _rejected(OutcomeCode.API_FAILED)
            self.last_message = "The one-time action could not be verified. It will not be retried."
        finally:
            if not revoke_called:
                try:
                    self._revoke_capabilities(context)
                except Exception:
                    pass
            clear_ok = self._clear_safely()
            if not clear_ok:
                self._blocked_frame_key = context.frame_key
                self.last_message = "The paused frame could not be cleared. Keep the action disabled and review the window."
                if outcome.status is OutcomeStatus.QUEUED:
                    outcome = _unknown(OutcomeCode.QUEUED_UNVERIFIED)
                elif outcome.status is OutcomeStatus.REJECTED and outcome.code is not OutcomeCode.CANCELLED:
                    outcome = _rejected(OutcomeCode.API_FAILED)
            self._active = None
            self._busy = False
        return outcome

    def cancel(self, prompt: DirectionConfirmation) -> DispatchOutcome:
        return self.confirm(prompt, False)

    def invalidate(self) -> None:
        """Call on FocusOut, stop, page/scope changes, or frame replacement."""
        if not self._on_owner_thread():
            return
        self._epoch += 1
        prompt = self._pending or self._active
        self._pending = None
        if prompt is not None:
            self._gate.cancel(prompt._request)
        if self._busy:
            return
        self._busy = True
        context = prompt._request.context if prompt is not None else None
        try:
            self._revoke_capabilities(context)
        except Exception:
            pass
        clear_ok = self._clear_safely()
        if clear_ok:
            self._blocked_frame_key = None
            self.last_message = "The one-time direction was cleared because the frame or selection changed."
        else:
            if context is not None:
                self._blocked_frame_key = context.frame_key
            self.last_message = "The paused frame could not be cleared. Keep the action disabled."
        self._busy = False

    def _prepare(
        self,
        direction: Direction,
        suggestion: KeyboardDirectionSuggestion | None,
    ) -> DirectionConfirmation | None:
        if not self._on_owner_thread() or self._busy or self._pending is not None:
            self.last_message = "Finish or cancel the current one-time action first."
            return None
        try:
            context = self._context_provider(direction)
            if type(context) is not WindowActionContext or context.direction is not direction:
                raise ValueError("The selected frame context is unavailable")
            if context.frame_key == self._blocked_frame_key:
                raise ValueError("The previous paused frame could not be cleared")
            if self._blocked_frame_key is not None:
                self._blocked_frame_key = None
            request = self._gate.prepare(context)
        except Exception:
            self.last_message = "A current, unmasked paused frame is required for this direction."
            return None
        target_label = _safe_target_label(context.target.title)
        confirmation_text = (
            f"Confirm one {direction.value} key attempt for {target_label}. "
            "The app will request focus once and stop screen capture plus earlier AI access. "
            "It will try the key only while this same window remains current and unobscured. "
            "The window may ignore the message and no game action can be confirmed."
        )
        prompt = DirectionConfirmation(
            direction=direction,
            target_label=target_label,
            confirmation_text=confirmation_text,
            default_button="Cancel",
            _request=request,
            _suggestion=suggestion,
        )
        self._pending = prompt
        self.last_message = confirmation_text
        return prompt

    def _prompt_is_current(self, prompt: DirectionConfirmation, epoch: int) -> bool:
        if self._epoch != epoch:
            return False
        try:
            current = self._context_provider(prompt.direction)
        except Exception:
            return False
        if current != prompt._request.context:
            return False
        expected = prompt._suggestion
        if expected is None:
            return True
        actual = self._read_suggestion()
        return _same_suggestion(expected, actual)

    def _context_for_active(self, prompt: DirectionConfirmation, epoch: int) -> WindowActionContext | None:
        if self._active is not prompt or self._epoch != epoch:
            return None
        try:
            return self._context_provider(prompt.direction)
        except Exception:
            return None

    def _read_suggestion(self) -> KeyboardDirectionSuggestion | None:
        try:
            suggestion = self._keyboard_suggestion_provider()
        except Exception:
            return None
        return suggestion if type(suggestion) is KeyboardDirectionSuggestion else None

    def _context_is_available(self) -> bool:
        try:
            context = self._context_provider(Direction.UP)
        except Exception:
            return False
        if (type(context) is not WindowActionContext or context.direction is not Direction.UP
                or not self._gate.is_context_fresh(context)):
            return False
        if context.frame_key == self._blocked_frame_key:
            return False
        self._blocked_frame_key = None
        return True

    def _clear_safely(self) -> bool:
        try:
            return self._clear_observation() is True
        except Exception:
            return False

    def _on_owner_thread(self) -> bool:
        return threading.get_ident() == self._owner_thread


def _suggestion_direction(suggestion: KeyboardDirectionSuggestion | None) -> Direction | None:
    if type(suggestion) is not KeyboardDirectionSuggestion or suggestion.token is None:
        return None
    if (type(suggestion.status) is not str or suggestion.status != "supported"
            or type(suggestion.action_source) is not str or suggestion.action_source != "keyboard"
            or type(suggestion.action_reason) is not str or suggestion.action_reason != "supported"
            or type(suggestion.action_support_count) is not int
            or suggestion.action_support_count < 2
            or type(suggestion.action) is not int):
        return None
    if suggestion.action == -1:
        return Direction.LEFT
    if suggestion.action == 1:
        return Direction.RIGHT
    return None


def _same_suggestion(first, second) -> bool:
    return (
        type(second) is KeyboardDirectionSuggestion
        and first.token is second.token
        and first.status == second.status
        and first.action_source == second.action_source
        and first.action_reason == second.action_reason
        and first.action_support_count == second.action_support_count
        and first.action == second.action
    )


def _safe_target_label(value: str) -> str:
    if type(value) is not str:
        return "Selected window"
    label = "".join(character for character in value if character.isprintable()).strip()
    if not label:
        return "Selected window"
    return label[:80]


def describe_action_outcome(outcome: DispatchOutcome) -> str:
    if type(outcome) is not DispatchOutcome:
        return "The action result could not be verified. Do not retry automatically."
    if outcome.status is OutcomeStatus.QUEUED:
        return "Windows accepted the fixed key messages for the selected window. The game may ignore them."
    if outcome.status is OutcomeStatus.UNKNOWN:
        return "The action result is uncertain. The app will not retry it."
    if outcome.code is OutcomeCode.CANCELLED:
        return "The direction was cancelled and no key message was sent."
    return "No direction was verified for the current window and paused frame. Review them before another action."


def _rejected(code: OutcomeCode) -> DispatchOutcome:
    return DispatchOutcome(OutcomeStatus.REJECTED, code)


def _unknown(code: OutcomeCode) -> DispatchOutcome:
    return DispatchOutcome(OutcomeStatus.UNKNOWN, code)
