"""Shared cancellation token (package §4 "Cancellation enforcement", §7).

A state-enum change alone stops nothing. This token is the single
cancellation signal that the supervisor, action scheduler, agent
dispatcher, probe scheduler and test runner all consult: cancelling it
refuses NEW work immediately and notifies registered components.

Semantics pinned by the package:
- cancellation is an event with a timestamp, not a shutdown success;
- duplicate cancellation is idempotent (first reason/timestamp win);
- cancellation is monotonic — there is no resume;
- callbacks registered after the fact still fire (late wiring stops).
"""

from __future__ import annotations

from collections.abc import Callable

from workflo_schema.contracts.common import CanonicalTimestamp, utc_now_ms

__all__ = [
    "CancellationAlreadyFinal",
    "CancellationToken",
    "GuestCancelledError",
    "cancel_supervisor",
]


class GuestCancelledError(RuntimeError):
    """A component refused new work because cancellation was received."""


class CancellationAlreadyFinal(RuntimeError):
    """An illegal transition back out of cancellation was attempted."""


class CancellationToken:
    """One boolean of truth for 'cancellation was received', plus wiring."""

    def __init__(self, *, now_fn: Callable[[], str] = utc_now_ms):
        self._cancelled = False
        self._reason: str | None = None
        self._cancelled_at: CanonicalTimestamp | None = None
        self._callbacks: list[Callable[[str, CanonicalTimestamp], None]] = []
        self._now = now_fn

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def cancelled_at(self) -> CanonicalTimestamp | None:
        return self._cancelled_at

    def cancel(self, reason: str, *, at: CanonicalTimestamp | None = None) -> bool:
        """Record cancellation. Returns True only for the FIRST cancel —
        duplicate cancellation is idempotent."""
        if self._cancelled:
            return False
        self._cancelled = True
        self._reason = reason
        self._cancelled_at = at or self._now()
        for callback in list(self._callbacks):
            self._fire(callback)
        return True

    def on_cancel(self, callback: Callable[[str, CanonicalTimestamp], None]) -> None:
        """Register a component's stop-hook. Fires immediately if the
        token is already cancelled (late wiring must still stop work)."""
        self._callbacks.append(callback)
        if self._cancelled:
            self._fire(callback)

    def _fire(self, callback: Callable[[str, CanonicalTimestamp], None]) -> None:
        """Invoke a stop-hook with the recorded cancellation record.

        Only reachable once cancelled, so both fields are set; the guards
        keep the types honest without asserting on runtime state.
        """
        reason = self._reason
        cancelled_at = self._cancelled_at
        if reason is None or cancelled_at is None:
            return
        callback(reason, cancelled_at)

    def allow_new_work(self) -> bool:
        return not self._cancelled

    def check(self) -> None:
        """Raise if cancelled — the gate every action loop consults."""
        if self._cancelled:
            raise GuestCancelledError(
                f"cancellation received ({self._reason} at "
                f"{self._cancelled_at}); refusing new work"
            )

    def resume(self) -> None:
        raise CancellationAlreadyFinal(
            "cancellation is monotonic; a cancelled attempt never resumes"
        )


def cancel_supervisor(supervisor, reason: str) -> bool:
    """Cancel through the supervisor's shared token. Idempotent."""
    return supervisor.cancellation_token.cancel(reason)
