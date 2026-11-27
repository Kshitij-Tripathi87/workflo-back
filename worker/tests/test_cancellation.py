"""Cancellation token tests (package §4/§7): state change must STOP work.

Cancellation is an event with a timestamp, not a successful shutdown.
The token is shared: the supervisor, action schedulers, probe scheduler
and test runner all consult the SAME token, so a cancellation stops new
actions immediately. Duplicate cancellation is idempotent.
"""

from __future__ import annotations

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.cancellation import (
    CancellationAlreadyFinal,
    CancellationToken,
    GuestCancelledError,
)
from workflo_worker_host.guest_supervisor import (
    GuestCapabilityV1,
    GuestSupervisor,
    SupervisorState,
)


def _capability() -> GuestCapabilityV1:
    return GuestCapabilityV1(
        capability_id="cap-1",
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest="sha256:" + "ab" * 32,
        allowed_operations=("tests.execute",),
        issued_at=utc_now_ms(),
        expires_at="2099-01-01T00:00:00.000Z",
    )


def test_cancel_sets_state_reason_and_timestamp_once():
    token = CancellationToken()
    assert token.cancelled is False
    assert token.cancel("host_request", at="2026-11-12T00:00:00.000Z") is True
    assert token.cancelled is True
    assert token.reason == "host_request"
    assert token.cancelled_at == "2026-11-12T00:00:00.000Z"
    # Duplicate cancellation is idempotent: first reason wins.
    assert token.cancel("deadline") is False
    assert token.reason == "host_request"


def test_callbacks_fire_exactly_once():
    token = CancellationToken()
    seen = []
    token.on_cancel(lambda reason, at: seen.append((reason, at)))
    token.cancel("host_request")
    token.cancel("host_request")
    assert len(seen) == 1


def test_callback_registered_after_cancel_fires_immediately():
    """Late wiring must still stop the component (§7.4)."""
    token = CancellationToken()
    token.cancel("host_request")
    seen = []
    token.on_cancel(lambda reason, at: seen.append(reason))
    assert seen == ["host_request"]


def test_check_raises_and_allow_new_work_flips():
    token = CancellationToken()
    token.check()  # no-op while active
    assert token.allow_new_work() is True
    token.cancel("channel_lost")
    with pytest.raises(GuestCancelledError):
        token.check()
    assert token.allow_new_work() is False


def test_terminal_cancellation_cannot_be_unmade():
    token = CancellationToken()
    token.cancel("host_request")
    with pytest.raises(CancellationAlreadyFinal):
        token.resume()  # there is no resume: cancellation is monotonic


def test_supervisor_wires_token_to_cancellation_message():
    sent: list = []
    supervisor = GuestSupervisor(capability=_capability(), send_frame=sent.append)
    assert supervisor.cancellation_token.allow_new_work()
    supervisor.verify_identity("attempt-1", "sbx-1")
    supervisor.announce_ready()
    from workflo_worker_host.protocol import (
        GuestMessageType,
        build_guest_message,
        frame_message,
    )

    frame = frame_message(
        build_guest_message(
            message_id="host-1",
            attempt_id="attempt-1",
            sandbox_id="sbx-1",
            sequence_number=1,
            message_type=GuestMessageType.RUN_CANCELLATION_RECEIVED,
            sent_at=utc_now_ms(),
        )
    )
    assert supervisor.receive_host_message(frame) == "cancellation_recorded"
    assert supervisor.state is SupervisorState.CANCELLATION_RECEIVED
    assert supervisor.cancellation_token.cancelled is True


def test_supervisor_refuses_new_actions_after_cancellation():
    sent: list = []
    supervisor = GuestSupervisor(capability=_capability(), send_frame=sent.append)
    supervisor.verify_identity("attempt-1", "sbx-1")
    supervisor.announce_ready()
    from workflo_worker_host.cancellation import cancel_supervisor

    cancel_supervisor(supervisor, reason="host_request")
    with pytest.raises(GuestCancelledError):
        supervisor.start_action("action-1")
    # Heartbeat remains allowed: bounded final status evidence (§7.5).
    supervisor.heartbeat({"state": "CANCELLATION_RECEIVED"})


def test_duplicate_cancellation_keeps_first_timestamp():
    sent: list = []
    supervisor = GuestSupervisor(capability=_capability(), send_frame=sent.append)
    supervisor.verify_identity("attempt-1", "sbx-1")
    supervisor.announce_ready()
    from workflo_worker_host.cancellation import cancel_supervisor

    assert cancel_supervisor(supervisor, "host_request") is True
    first = supervisor.cancellation_token.cancelled_at
    assert cancel_supervisor(supervisor, "deadline") is False
    assert supervisor.cancellation_token.cancelled_at == first
