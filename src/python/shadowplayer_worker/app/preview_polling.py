"""Single-callback polling loop helpers. OpenAI-Codex."""


class SingleCallbackLoop:
    """Keep at most one scheduled callback and invalidate canceled generations."""

    def __init__(self, schedule, cancel, *, delay_ms=50):
        if not callable(schedule) or not callable(cancel):
            raise ValueError("A scheduler and cancellation callback are required")
        if type(delay_ms) is not int or delay_ms < 1:
            raise ValueError("Callback delay must be a positive integer")
        self._schedule = schedule
        self._cancel = cancel
        self._delay_ms = delay_ms
        self._pending = None
        self._generation = 0

    @property
    def pending(self):
        return self._pending is not None

    def schedule(self, callback):
        if not callable(callback):
            raise ValueError("A callback is required")
        if self._pending is not None:
            return False
        generation = self._generation

        def invoke():
            if generation != self._generation:
                return
            self._pending = None
            callback()

        self._pending = self._schedule(self._delay_ms, invoke)
        return True

    def cancel(self):
        self._generation += 1
        pending = self._pending
        self._pending = None
        if pending is None:
            return False
        self._cancel(pending)
        return True


def discard_dimension_mismatch(previous, incoming, clear_scope):
    """Close a changed-size frame and revoke its crop/mask authorization before reuse."""
    if previous is None or previous.size == incoming.size:
        return False
    incoming.close()
    clear_scope()
    return True


# Signature: OpenAI-Codex
