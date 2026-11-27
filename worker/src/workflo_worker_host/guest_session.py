"""Guest-side host session (package §4 "Host→guest binding").

The guest validates host messages with the same rigor the host applies
to guest messages: MAC (when a capability-derived key is bound), strict
schemas, attempt/sandbox binding, direction (host→guest types ONLY),
and a strictly increasing host sequence space (gaps and replays are
errors). The guest never widens its authority by accepting a message
type it does not own.
"""

from __future__ import annotations

from workflo_worker_host.protocol import (
    HOST_TO_GUEST_MESSAGE_TYPES,
    BindingError,
    DirectionError,
    GuestMessageV1,
    SequenceError,
    parse_frame,
    verify_frame_mac,
)

__all__ = ["GuestHostSession"]


class GuestHostSession:
    """Stateful guest verifier for the one host control connection."""

    def __init__(
        self,
        *,
        attempt_id: str,
        sandbox_id: str,
        mac_key: bytes | None = None,
    ):
        self.attempt_id = attempt_id
        self.sandbox_id = sandbox_id
        self._mac_key = mac_key
        self._last_sequence = 0
        self.messages_received = 0

    def set_mac_key(self, mac_key: bytes) -> None:
        """Bind the capability-derived session key (after bootstrap).
        From this point every inbound frame MUST carry a valid MAC."""
        if len(mac_key) < 32:
            raise ValueError("session MAC key must be at least 256 bits")
        self._mac_key = mac_key

    def receive(self, data: bytes) -> GuestMessageV1:
        if self._mac_key is not None:
            data = verify_frame_mac(data, self._mac_key)
        message = parse_frame(data)

        if (
            message.attempt_id != self.attempt_id
            or message.sandbox_id != self.sandbox_id
        ):
            raise BindingError(
                f"host message bound to {message.attempt_id}/"
                f"{message.sandbox_id}, guest expects "
                f"{self.attempt_id}/{self.sandbox_id}"
            )

        if message.message_type not in HOST_TO_GUEST_MESSAGE_TYPES:
            raise DirectionError(
                f"{message.message_type.value} is not a host→guest type; "
                "the guest refuses guest-only message types from the host"
            )

        if message.sequence_number != self._last_sequence + 1:
            raise SequenceError(
                f"host sequence gap or replay: expected "
                f"{self._last_sequence + 1}, got {message.sequence_number}"
            )
        self._last_sequence = message.sequence_number
        self.messages_received += 1
        return message

    @property
    def last_sequence(self) -> int:
        return self._last_sequence
