"""Fail-closed Linux selected-window adapter. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

from .window_action import Direction, WindowIdentitySnapshot


class LinuxWindowActionAdapter:
    """Adapt verified LinuxWindows calls to the existing single-use action gate."""

    def __init__(self, api) -> None:
        if api is None:
            raise ValueError("A verified LinuxWindows API is required")
        for name in (
            "foreground_target", "identify", "scope_uncovered",
            "request_foreground", "send_direction_event",
        ):
            if not callable(getattr(api, name, None)):
                raise TypeError("The Linux window action API is incomplete")
        self._api = api

    def _snapshot(self, target) -> WindowIdentitySnapshot | None:
        try:
            return WindowIdentitySnapshot.from_selected_target(target)
        except (AttributeError, TypeError, ValueError):
            return None

    def _resolve(self, expected: WindowIdentitySnapshot):
        if type(expected) is not WindowIdentitySnapshot:
            return None
        try:
            actual = self._api.identify(expected.handle)
            if self._snapshot(actual) != expected:
                return None
            return actual
        except Exception:
            return None

    def _application_is_foreground(self, application_pid: int) -> bool:
        if type(application_pid) is not int or application_pid <= 0:
            return False
        try:
            actual = self._api.foreground_target()
            snapshot = self._snapshot(actual)
            return snapshot is not None and snapshot.pid == application_pid
        except Exception:
            return False

    def _target_is_current(self, target: WindowIdentitySnapshot) -> bool:
        return self._resolve(target) is not None

    def _target_scope_is_uncovered(
        self,
        target: WindowIdentitySnapshot,
        source_rect: tuple[int, int, int, int],
    ) -> bool:
        actual = self._resolve(target)
        if actual is None:
            return False
        try:
            return self._api.scope_uncovered(actual, source_rect, masks=()) is True
        except Exception:
            return False

    def _request_target_foreground(self, target: WindowIdentitySnapshot) -> bool:
        actual = self._resolve(target)
        if actual is None:
            return False
        try:
            return self._api.request_foreground(actual) is True
        except Exception:
            return False

    def _target_is_foreground(self, target: WindowIdentitySnapshot) -> bool:
        actual = self._resolve(target)
        if actual is None:
            return False
        try:
            foreground = self._api.foreground_target()
            return self._snapshot(foreground) == target
        except Exception:
            return False

    def _post_direction(
        self,
        target: WindowIdentitySnapshot,
        direction: Direction,
        pressed: bool,
    ) -> bool:
        if type(direction) is not Direction or type(pressed) is not bool:
            return False
        actual = self._resolve(target)
        if actual is None:
            return False
        if pressed and not self._target_is_foreground(target):
            return False
        try:
            return self._api.send_direction_event(actual, direction, pressed) is True
        except Exception:
            return False


# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
