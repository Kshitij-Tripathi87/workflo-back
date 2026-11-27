"""HostProtocolSession tests (package §4/§5/§7).

The host-side session validates EVERYTHING the guest sends: MAC (when a
capability-derived key is bound), schema, attempt/sandbox binding,
direction (guest-only types), first-message rule (guest_ready first),
strict sequence, terminal-state lateness, and heartbeat deadlines on
HOST monotonic time. Readiness requires proof of possession of the
one-time capability secret, then atomic consume-once.
"""

from __future__ import annotations

import secrets

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.capability import (
    CapabilityReplayError,
    ConsumeOnceRegistry,
    compute_challenge_proof,
    derive_session_key,
    issue_guest_capability,
)
from workflo_worker_host.guest_supervisor import GuestSupervisor
from workflo_worker_host.host_session import (
    HostProtocolSession,
    LateMessageError,
    SessionState,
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


def _issue(**overrides):
    values = {
        "attempt_id": ATTEMPT,
        "sandbox_id": SANDBOX,
        "policy_digest": "sha256:" + "ab" * 32,
        "allowed_operations": ("tests.execute",),
        "ttl_seconds": 300,
        "issued_by": "control-plane-1",
    }
    values.update(overrides)
    return issue_guest_capability(**values)


def _ready_frame(issue, nonce, session_id="vsock-cid-7", seq=1, **payload_overrides):
    payload = {
        "supervisor_version": "0.1.0",
        "capability_digest": issue.capability.digest(),
        "policy_digest": issue.capability.policy_digest,
        "challenge_proof": compute_challenge_proof(
            issue.secret_hex,
            nonce=nonce,
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            policy_digest=issue.capability.policy_digest,
            session_id=session_id,
        ),
    }
    payload.update(payload_overrides)
    return frame_message(
        build_guest_message(
            message_id="guest-00000001",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=seq,
            message_type=GuestMessageType.GUEST_READY,
            sent_at=utc_now_ms(),
            payload=payload,
        )
    )


def _session(**overrides) -> HostProtocolSession:
    values = {"attempt_id": ATTEMPT, "sandbox_id": SANDBOX}
    values.update(overrides)
    return HostProtocolSession(**values)


# -- first message + direction -------------------------------------------


def test_first_message_must_be_guest_ready():
    session = _session()
    frame = frame_message(
        build_guest_message(
            message_id="guest-1",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=1,
            message_type=GuestMessageType.LIFECYCLE_HEARTBEAT,
            sent_at=utc_now_ms(),
        )
    )
    with pytest.raises(ProtocolError, match="first guest message"):
        session.receive(frame)


def test_guest_channel_rejects_host_only_types():
    """RUN_CANCELLATION_RECEIVED is host→guest; a 'guest' sending it is
    a direction violation (package §4)."""
    session = _session()
    frame = frame_message(
        build_guest_message(
            message_id="guest-1",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=1,
            message_type=GuestMessageType.SHUTDOWN_REQUESTED,
            sent_at=utc_now_ms(),
        )
    )
    with pytest.raises(DirectionError):
        session.receive(frame)


def test_binding_and_sequence_enforced():
    session = _session()
    frame = frame_message(
        build_guest_message(
            message_id="guest-1",
            attempt_id="attempt-other",
            sandbox_id=SANDBOX,
            sequence_number=1,
            message_type=GuestMessageType.GUEST_READY,
            sent_at=utc_now_ms(),
            payload={"challenge_proof": "0" * 64},
        )
    )
    with pytest.raises(BindingError):
        session.receive(frame)

    session2 = _session()
    session2.receive(
        frame_message(
            build_guest_message(
                message_id="guest-1",
                attempt_id=ATTEMPT,
                sandbox_id=SANDBOX,
                sequence_number=1,
                message_type=GuestMessageType.GUEST_READY,
                sent_at=utc_now_ms(),
            )
        )
    )
    with pytest.raises(SequenceError):
        session2.receive(
            frame_message(
                build_guest_message(
                    message_id="guest-2",
                    attempt_id=ATTEMPT,
                    sandbox_id=SANDBOX,
                    sequence_number=1,
                    message_type=GuestMessageType.LIFECYCLE_HEARTBEAT,
                    sent_at=utc_now_ms(),
                )
            )
        )


# -- readiness: proof + consume-once (§5.7) ------------------------------


def test_readiness_requires_proof_then_consumes_once():
    issue = _issue()
    nonce = secrets.token_hex(32)
    registry = ConsumeOnceRegistry()
    session = _session()
    message = session.receive(_ready_frame(issue, nonce))
    assert session.state is SessionState.AWAITING_READY  # not ready until verified
    registry_record = session.complete_readiness(
        message,
        issue=issue,
        nonce=nonce,
        registry=registry,
        session_id="vsock-cid-7",
    )
    assert session.state is SessionState.READY
    assert registry.is_consumed(issue.capability.capability_id, ATTEMPT)
    assert registry_record.capability_id == issue.capability.capability_id


def test_readiness_with_wrong_proof_refused_and_not_consumed():
    issue = _issue()
    nonce = secrets.token_hex(32)
    registry = ConsumeOnceRegistry()
    session = _session()
    message = session.receive(_ready_frame(issue, nonce))
    with pytest.raises(ProtocolError, match="proof"):
        session.complete_readiness(
            message,
            issue=issue,
            nonce=secrets.token_hex(32),  # different nonce: proof invalid
            registry=registry,
            session_id="vsock-cid-7",
        )
    assert session.state is SessionState.AWAITING_READY
    assert not registry.is_consumed(issue.capability.capability_id, ATTEMPT)


def test_readiness_with_tampered_capability_digest_refused():
    issue = _issue()
    nonce = secrets.token_hex(32)
    session = _session()
    message = session.receive(_ready_frame(issue, nonce))
    message_payload = dict(message.payload)
    message_payload["capability_digest"] = "sha256:" + "de" * 32
    with pytest.raises(ProtocolError, match="capability"):
        session.complete_readiness(
            message.model_copy(update={"payload": message_payload}),
            issue=issue,
            nonce=nonce,
            registry=ConsumeOnceRegistry(),
            session_id="vsock-cid-7",
        )


def test_replayed_guest_ready_after_consumption_rejected():
    issue = _issue()
    nonce = secrets.token_hex(32)
    registry = ConsumeOnceRegistry()
    session = _session()
    message = session.receive(_ready_frame(issue, nonce))
    session.complete_readiness(
        message, issue=issue, nonce=nonce, registry=registry,
        session_id="vsock-cid-7",
    )
    # A second guest_ready (replay within the validity window) must fail
    # the consume-once check even though the proof itself is valid.
    with pytest.raises(CapabilityReplayError):
        session.complete_readiness(
            message, issue=issue, nonce=nonce, registry=registry,
            session_id="vsock-cid-7",
        )


def test_second_guest_ready_on_same_session_fails_sequence():
    issue = _issue()
    nonce = secrets.token_hex(32)
    session = _session()
    message = session.receive(_ready_frame(issue, nonce))
    session.complete_readiness(
        message, issue=issue, nonce=nonce, registry=ConsumeOnceRegistry(),
        session_id="vsock-cid-7",
    )
    with pytest.raises(SequenceError):
        session.receive(_ready_frame(issue, nonce, seq=1))


# -- terminal state / lateness (§7) --------------------------------------


def test_message_after_terminal_rejected_as_late_and_recorded():
    session = _session()
    issue = _issue()
    nonce = secrets.token_hex(32)
    message = session.receive(_ready_frame(issue, nonce))
    session.complete_readiness(
        message, issue=issue, nonce=nonce, registry=ConsumeOnceRegistry(),
        session_id="vsock-cid-7",
    )
    session.mark_terminal("force_terminated")
    late_frame = frame_message(
        build_guest_message(
            message_id="guest-2",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=2,
            message_type=GuestMessageType.LIFECYCLE_HEARTBEAT,
            sent_at=utc_now_ms(),
        )
    )
    with pytest.raises(LateMessageError):
        session.receive(late_frame)
    assert len(session.late_messages) == 1
    assert session.late_messages[0]["reason"] == "force_terminated"


def test_terminal_is_monotonic():
    session = _session()
    session.mark_terminal("force_terminated")
    session.mark_terminal("again")
    assert session.terminal_reason == "force_terminated"


# -- heartbeat deadlines on host monotonic time (§7) ---------------------


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_heartbeat_overdue_uses_host_monotonic_clock():
    clock = FakeClock()
    session = _session(monotonic=clock, heartbeat_timeout_seconds=60)
    issue = _issue()
    nonce = secrets.token_hex(32)
    message = session.receive(_ready_frame(issue, nonce))
    session.complete_readiness(
        message, issue=issue, nonce=nonce, registry=ConsumeOnceRegistry(),
        session_id="vsock-cid-7",
    )
    clock.now += 30
    assert not session.is_heartbeat_overdue()
    clock.now += 31  # 61s since last guest frame
    assert session.is_heartbeat_overdue()
    # Guest-provided timestamps are never consulted for the deadline.
    heartbeat = frame_message(
        build_guest_message(
            message_id="guest-2",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=2,
            message_type=GuestMessageType.LIFECYCLE_HEARTBEAT,
            sent_at="2020-01-01T00:00:00.000Z",  # stale guest clock: irrelevant
            payload={"state": "WORKING"},
        )
    )
    session.receive(heartbeat)
    clock.now += 1
    assert not session.is_heartbeat_overdue()


# -- MAC required when a session key is bound ----------------------------


def test_session_with_key_requires_mac_on_every_frame():
    issue = _issue()
    nonce = secrets.token_hex(32)
    key = derive_session_key(
        issue.secret_hex,
        attempt_id=ATTEMPT,
        sandbox_id=SANDBOX,
        capability_id=issue.capability.capability_id,
    )
    session = _session(mac_key=key)

    unsealed = _ready_frame(issue, nonce)
    with pytest.raises(ProtocolError, match="MAC"):
        session.receive(unsealed)

    sealed = unsealed + _mac(key, unsealed)
    message = session.receive(sealed)
    session.complete_readiness(
        message, issue=issue, nonce=nonce,
        registry=ConsumeOnceRegistry(), session_id="vsock-cid-7",
    )
    assert session.state is SessionState.READY


def _mac(key: bytes, frame: bytes) -> bytes:
    import hashlib
    import hmac as hmac_mod

    return hmac_mod.new(key, frame, hashlib.sha256).digest()


def test_sealed_frame_with_tampered_mac_rejected():
    issue = _issue()
    nonce = secrets.token_hex(32)
    key = derive_session_key(
        issue.secret_hex,
        attempt_id=ATTEMPT,
        sandbox_id=SANDBOX,
        capability_id=issue.capability.capability_id,
    )
    session = _session(mac_key=key)
    frame = bytearray(_ready_frame(issue, nonce) + _mac(key, _ready_frame(issue, nonce)))
    frame[-1] ^= 0xFF
    with pytest.raises(ProtocolError, match="MAC"):
        session.receive(bytes(frame))


# -- end-to-end supervisor ↔ host session (both directions) --------------


def test_supervisor_ready_with_proof_accepted_by_host_session():
    """The real guest supervisor, bootstrapped over the channel, produces
    a guest_ready the HostProtocolSession accepts and consumes once."""
    issue = _issue()
    nonce = secrets.token_hex(32)
    sent: list = []
    supervisor = GuestSupervisor(capability=issue.capability, send_frame=sent.append)
    supervisor.verify_identity(ATTEMPT, SANDBOX)
    supervisor.receive_bootstrap(
        {"nonce": nonce, "session_id": "vsock-cid-7", "secret_hex": issue.secret_hex}
    )
    supervisor.announce_ready()

    registry = ConsumeOnceRegistry()
    # The bootstrapped supervisor seals every outbound frame, so the host
    # session must hold the same capability-derived key to open it.
    session = _session(
        mac_key=derive_session_key(
            issue.secret_hex,
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            capability_id=issue.capability.capability_id,
        )
    )
    message = session.receive(sent[0])
    session.complete_readiness(
        message, issue=issue, nonce=nonce, registry=registry,
        session_id="vsock-cid-7",
    )
    assert session.state is SessionState.READY
    assert registry.is_consumed(issue.capability.capability_id, ATTEMPT)


def test_bootstrap_with_wrong_capability_refused():
    issue = _issue()
    sent: list = []
    supervisor = GuestSupervisor(capability=issue.capability, send_frame=sent.append)
    from workflo_worker_host.guest_supervisor import GuestIdentityError

    with pytest.raises(GuestIdentityError):
        supervisor.receive_bootstrap(
            {
                "nonce": secrets.token_hex(32),
                "session_id": "vsock-cid-7",
                "secret_hex": issue.secret_hex,
            },
            attempt_id="attempt-OTHER",
            sandbox_id=SANDBOX,
        )
    # Nothing was announced; the guest stays silent until verified.
    assert sent == []
