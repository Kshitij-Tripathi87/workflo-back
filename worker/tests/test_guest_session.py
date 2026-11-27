"""GuestHostSession tests (package §4): host→guest gets the same rigor.

The guest validates host messages exactly as strictly: binding, host
sequence space, direction (host-only types), and MAC when a key is
bound. The supervisor consumes the session for every inbound frame.
"""

from __future__ import annotations

import secrets

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.capability import (
    derive_session_key,
    issue_guest_capability,
)
from workflo_worker_host.guest_session import GuestHostSession
from workflo_worker_host.guest_supervisor import (
    GuestCapabilityV1,
    GuestSupervisor,
    SupervisorState,
)
from workflo_worker_host.protocol import (
    BindingError,
    DirectionError,
    GuestMessageType,
    ProtocolError,
    SequenceError,
    build_guest_message,
    frame_message,
)

ATTEMPT = "attempt-1"
SANDBOX = "sbx-1"


def _capability() -> GuestCapabilityV1:
    return GuestCapabilityV1(
        capability_id="cap-1",
        attempt_id=ATTEMPT,
        sandbox_id=SANDBOX,
        policy_digest="sha256:" + "ab" * 32,
        allowed_operations=("tests.execute",),
        issued_at=utc_now_ms(),
        expires_at="2099-01-01T00:00:00.000Z",
    )


def _host_frame(seq=1, kind=GuestMessageType.RUN_CANCELLATION_RECEIVED, **overrides):
    values = {
        "message_id": f"host-{seq}",
        "attempt_id": ATTEMPT,
        "sandbox_id": SANDBOX,
        "sequence_number": seq,
        "message_type": kind,
        "sent_at": utc_now_ms(),
        "payload": {},
    }
    values.update(overrides)
    return frame_message(build_guest_message(**values))


def _session(**overrides) -> GuestHostSession:
    values = {"attempt_id": ATTEMPT, "sandbox_id": SANDBOX}
    values.update(overrides)
    return GuestHostSession(**values)


def test_host_message_binding_enforced():
    session = _session()
    with pytest.raises(BindingError):
        session.receive(_host_frame(attempt_id="attempt-other"))


def test_host_sequence_strict_and_in_its_own_space():
    session = _session()
    session.receive(_host_frame(1))
    session.receive(_host_frame(2))
    with pytest.raises(SequenceError):
        session.receive(_host_frame(2))  # replay


def test_guest_channel_rejects_guest_only_types():
    session = _session()
    with pytest.raises(DirectionError):
        session.receive(_host_frame(kind=GuestMessageType.GUEST_READY))
    with pytest.raises(DirectionError):
        session.receive(_host_frame(kind=GuestMessageType.LIFECYCLE_HEARTBEAT))


def test_supervisor_uses_session_and_rejects_sequence_gap():
    sent: list = []
    supervisor = GuestSupervisor(capability=_capability(), send_frame=sent.append)
    supervisor.verify_identity(ATTEMPT, SANDBOX)
    supervisor.announce_ready()
    assert supervisor.receive_host_message(_host_frame(1)) == "cancellation_recorded"
    with pytest.raises(SequenceError):
        supervisor.receive_host_message(_host_frame(3))


def test_supervisor_mac_key_seals_outbound_and_unseals_inbound():
    issue = issue_guest_capability(
        attempt_id=ATTEMPT,
        sandbox_id=SANDBOX,
        policy_digest="sha256:" + "ab" * 32,
        allowed_operations=("tests.execute",),
        ttl_seconds=300,
        issued_by="control-plane-1",
    )
    nonce = secrets.token_hex(32)
    sent: list = []
    supervisor = GuestSupervisor(capability=issue.capability, send_frame=sent.append)
    supervisor.verify_identity(ATTEMPT, SANDBOX)
    supervisor.receive_bootstrap(
        {"nonce": nonce, "session_id": "vsock-cid-7", "secret_hex": issue.secret_hex}
    )
    # After bootstrap, outbound frames are sealed.
    supervisor.announce_ready()
    assert len(sent[0]) > len(frame_message(
        build_guest_message(
            message_id="guest-00000001",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=1,
            message_type=GuestMessageType.GUEST_READY,
            sent_at=utc_now_ms(),
        )
    ))  # MAC trailer present

    # Inbound sealed frames are accepted; unsealed frames are refused.
    key = derive_session_key(
        issue.secret_hex,
        attempt_id=ATTEMPT,
        sandbox_id=SANDBOX,
        capability_id=issue.capability.capability_id,
    )
    import hashlib
    import hmac as hmac_mod

    sealed = _host_frame(1) + hmac_mod.new(
        key, _host_frame(1), hashlib.sha256
    ).digest()
    assert supervisor.receive_host_message(sealed) == "cancellation_recorded"
    with pytest.raises(ProtocolError, match="MAC"):
        supervisor.receive_host_message(_host_frame(2))


def test_guest_session_state_transitions_via_session_path():
    sent: list = []
    supervisor = GuestSupervisor(capability=_capability(), send_frame=sent.append)
    supervisor.verify_identity(ATTEMPT, SANDBOX)
    supervisor.announce_ready()
    supervisor.receive_host_message(_host_frame(1, GuestMessageType.SHUTDOWN_REQUESTED))
    assert supervisor.state is SupervisorState.STOPPING
