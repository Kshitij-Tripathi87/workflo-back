"""Host-side protocol session (package §4 "Host→guest binding", §5, §7).

The trusted host validates EVERYTHING a guest sends, with the same
rigor the guest channel already applies to itself:

- MAC verification when a capability-derived session key is bound;
- strict schemas and version (transport framing);
- attempt/sandbox binding on every message;
- direction allowlists: only guest→host types are legal here;
- the first guest message MUST be guest_ready (§5.6);
- strictly increasing sequence — gaps AND replays are errors;
- readiness = proof of possession of the one-time capability secret,
  then ATOMIC consume-once (replay within the validity window fails);
- terminal state is absorbing: later messages are rejected as late and
  recorded, never silently accepted (§7);
- heartbeat deadlines run on HOST monotonic time; guest timestamps are
  correlation hints, never timeout inputs (§7).

Guest-ready is a protocol handshake, not a cryptographic proof that the
guest kernel is uncompromised (§5) — receipts must not overstate it.
"""

from __future__ import annotations

import enum
import hmac
import time
from collections.abc import Callable

from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.capability import (
    CapabilityIssue,
    ConsumeOnceRegistry,
    ConsumeRecord,
    verify_challenge_proof,
)
from workflo_worker_host.protocol import (
    GUEST_TO_HOST_MESSAGE_TYPES,
    BindingError,
    DirectionError,
    GuestMessageType,
    GuestMessageV1,
    LateMessageError,
    ProtocolError,
    SequenceError,
    parse_frame,
    verify_frame_mac,
)

__all__ = [
    "HostProtocolSession",
    "SessionState",
]


class SessionState(str, enum.Enum):
    """Host-side channel state. Transitions are monotonic forward."""

    AWAITING_READY = "AWAITING_READY"
    READY = "READY"
    TERMINAL = "TERMINAL"


class HostProtocolSession:
    """Stateful host verifier for ONE guest control connection."""

    def __init__(
        self,
        *,
        attempt_id: str,
        sandbox_id: str,
        mac_key: bytes | None = None,
        heartbeat_timeout_seconds: int = 60,
        monotonic: Callable[[], float] = time.monotonic,
        now_fn: Callable[[], str] = utc_now_ms,
    ):
        self.attempt_id = attempt_id
        self.sandbox_id = sandbox_id
        self._mac_key = mac_key
        self._heartbeat_timeout = heartbeat_timeout_seconds
        self._monotonic = monotonic
        self._now = now_fn
        self.state = SessionState.AWAITING_READY
        self._last_sequence = 0
        self._last_activity_monotonic = monotonic()
        self.messages_received = 0
        self.terminal_reason: str | None = None
        self.late_messages: list[dict] = []
        self.readiness_record: dict | None = None

    # -- receive ----------------------------------------------------------

    def receive(self, data: bytes) -> GuestMessageV1:
        """Validate and admit one guest frame. Any violation fails closed."""
        if self._mac_key is not None:
            data = verify_frame_mac(data, self._mac_key)
        message = parse_frame(data)

        if self.state is SessionState.TERMINAL:
            # §7: a message after terminal is rejected and recorded as
            # late/stale — it never reopens the attempt.
            self.late_messages.append(
                {
                    "message_id": message.message_id,
                    "sequence": message.sequence_number,
                    "message_type": message.message_type.value,
                    "reason": self.terminal_reason,
                    "observed_at": self._now(),
                }
            )
            raise LateMessageError(
                f"message {message.message_id} arrived after terminal "
                f"state ({self.terminal_reason}); recorded as late/stale"
            )

        if (
            message.attempt_id != self.attempt_id
            or message.sandbox_id != self.sandbox_id
        ):
            raise BindingError(
                f"message bound to {message.attempt_id}/{message.sandbox_id}, "
                f"session expects {self.attempt_id}/{self.sandbox_id}"
            )

        if message.message_type not in GUEST_TO_HOST_MESSAGE_TYPES:
            raise DirectionError(
                f"{message.message_type.value} is not a guest→host type; "
                "the host channel refuses host-only message types"
            )

        if self.messages_received == 0 and (
            message.message_type is not GuestMessageType.GUEST_READY
        ):
            raise ProtocolError(
                f"first guest message was {message.message_type.value}, "
                "not guest_ready (§5.6)"
            )

        if message.sequence_number != self._last_sequence + 1:
            raise SequenceError(
                f"sequence gap or replay: expected "
                f"{self._last_sequence + 1}, got {message.sequence_number}"
            )
        self._last_sequence = message.sequence_number
        self.messages_received += 1
        self._last_activity_monotonic = self._monotonic()
        return message

    # -- readiness (§5.7) -------------------------------------------------

    def complete_readiness(
        self,
        message: GuestMessageV1,
        *,
        issue: CapabilityIssue,
        nonce: str,
        registry: ConsumeOnceRegistry,
        session_id: str,
    ) -> ConsumeRecord:
        """Verify the guest_ready challenge proof, then ATOMICALLY consume
        the capability and mark the channel READY.

        Order is fixed by §5.7: proof → atomic consume → READY. A replayed
        guest_ready fails the consume-once check even with a valid proof,
        and the session never becomes ready from a rejected attempt.
        """
        if message.message_type is not GuestMessageType.GUEST_READY:
            raise ProtocolError("complete_readiness requires a guest_ready message")
        payload = message.payload

        supplied_capability = payload.get("capability_digest")
        if not isinstance(supplied_capability, str) or not hmac.compare_digest(
            supplied_capability.encode(), issue.capability.digest().encode()
        ):
            raise ProtocolError(
                "guest_ready capability digest does not match the issued "
                "capability; refusing readiness"
            )

        supplied_policy = payload.get("policy_digest")
        if supplied_policy != issue.capability.policy_digest:
            raise ProtocolError(
                "guest_ready policy digest does not match the issued "
                "capability; refusing readiness"
            )

        supplied_version = payload.get("supervisor_version")
        if not isinstance(supplied_version, str) or not supplied_version:
            raise ProtocolError("guest_ready is missing supervisor_version")

        proof = payload.get("challenge_proof")
        if not isinstance(proof, str):
            raise ProtocolError("guest_ready is missing challenge_proof")
        proof_ok = False
        try:
            proof_ok = verify_challenge_proof(
                issue.secret_hex,
                proof,
                nonce=nonce,
                attempt_id=self.attempt_id,
                sandbox_id=self.sandbox_id,
                policy_digest=issue.capability.policy_digest,
                session_id=session_id,
            )
        except Exception as exc:  # malformed proof → rejected, not a crash
            raise ProtocolError(f"challenge proof rejected: {exc}") from exc
        if not proof_ok:
            raise ProtocolError(
                "challenge proof rejected: guest did not prove possession "
                "of the one-time capability secret"
            )

        # Atomic check-and-set: a duplicate delivery — a replayed
        # guest_ready on this connection, or the same capability replayed
        # on a reconnect — raises CapabilityReplayError here, and the
        # session does NOT become ready.
        record = registry.consume(
            issue.capability.capability_id,
            self.attempt_id,
            reason="guest_ready_verified",
        )
        if self.state is not SessionState.AWAITING_READY:
            raise ProtocolError(
                f"readiness cannot complete from state {self.state.value}"
            )
        self.state = SessionState.READY
        self.readiness_record = {
            "capability_id": issue.capability.capability_id,
            "consumed_at": record.consumed_at,
            "session_id": session_id,
            "supervisor_version": supplied_version,
            "message_sequence": message.sequence_number,
        }
        return record

    # -- terminal / heartbeat (§7) ---------------------------------------

    def mark_terminal(self, reason: str) -> None:
        """Terminal is absorbing: the first reason wins, forever."""
        if self.state is SessionState.TERMINAL:
            return
        self.terminal_reason = reason
        self.state = SessionState.TERMINAL

    def is_heartbeat_overdue(self, *, now: float | None = None) -> bool:
        """Deadline on HOST monotonic time — guest clocks are never
        consulted for timeout decisions (§7)."""
        current = self._monotonic() if now is None else now
        return (
            current - self._last_activity_monotonic
        ) > self._heartbeat_timeout

    @property
    def last_sequence(self) -> int:
        return self._last_sequence
