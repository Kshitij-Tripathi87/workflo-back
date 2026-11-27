"""Narrow guest/host protocol, message layer (brief §3.4, ADR-0022).

This module is TRANSPORT-AGNOSTIC: it defines the only messages a guest may
send, frames them for the vsock channel, and enforces every protocol rule
the brief requires:

- strict schemas (unknown fields rejected; unknown types rejected);
- attempt/sandbox binding (a message from another attempt is invalid);
- version negotiation (mismatched protocol version is a hard error);
- sequence numbers (gaps and replays are hard errors);
- mutual identity (message_id) and payload digests;
- message size limits at the frame layer.

There is no generic RPC here: no filesystem access, no shell execution, no
host process management, no Docker. Unknown operations are REJECTED, not
ignored. The transport (AF_VSOCK) is injected behind a small seam so the
protocol can be tested on any platform while real sockets stay
Linux-gated.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import struct
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator
from workflo_schema.contracts.canonical import (
    CanonicalizationError,
    canonical_bytes,
    digest_matches,
    digest_of,
)
from workflo_schema.contracts.common import (
    SCHEMA_VERSION,
    CanonicalTimestamp,
    DigestString,
    IdString,
)

__all__ = [
    "GUEST_TO_HOST_MESSAGE_TYPES",
    "HOST_TO_GUEST_MESSAGE_TYPES",
    "MAC_LENGTH",
    "MAX_MESSAGE_BYTES",
    "MAX_PAYLOAD_BYTES",
    "PROTOCOL_VERSION",
    "BindingError",
    "DirectionError",
    "FrameMacError",
    "GuestMessageType",
    "GuestMessageV1",
    "GuestProtocolSession",
    "IncompleteFrame",
    "LateMessageError",
    "ProtocolError",
    "SequenceError",
    "UnknownOperationError",
    "VersionMismatchError",
    "append_frame_mac",
    "build_guest_message",
    "frame_bytes",
    "frame_message",
    "parse_frame",
    "parse_frame_prefix",
    "verify_frame_mac",
]

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 1_048_576          # 1 MiB per message
MAX_PAYLOAD_BYTES = 786_432            # 768 KiB payload budget
MAC_LENGTH = 32                        # HMAC-SHA256 trailer (transport layer)
_FRAME_HEADER = struct.Struct(">I")


class ProtocolError(Exception):
    """Base class for protocol violations.

    Deliberately NOT a ValueError: pydantic wraps ValueError from validators
    into ValidationError, and protocol violations must surface as their
    explicit types (same rationale as EvidenceScopeError).
    """


class UnknownOperationError(ProtocolError):
    """An operation outside the frozen message registry."""


class VersionMismatchError(ProtocolError):
    """The peer speaks a different protocol version."""


class SequenceError(ProtocolError):
    """Sequence gap or replay."""


class BindingError(ProtocolError):
    """A message bound to a different attempt/sandbox."""


class DirectionError(ProtocolError):
    """A message type used on the wrong-direction channel (package §4:
    guest-only types on the host channel or host-only types in the guest
    channel are protocol violations, not oddities to ignore)."""


class FrameMacError(ProtocolError):
    """The transport-layer MAC is missing, truncated, or wrong."""


class LateMessageError(ProtocolError):
    """A message arrived after the host marked the attempt terminal
    (§7): rejected and recorded as late/stale, never accepted."""


class IncompleteFrame(Exception):
    """A stream buffer holds an incomplete frame (header or body).

    NOT a ProtocolError: an incomplete frame is a normal condition of a
    stream transport, not a peer violation. The framing adapter waits for
    more bytes; a violation (bad length, bad JSON, ...) raises ProtocolError.
    """


class GuestMessageType(str, Enum):
    """The frozen message registry (brief §3.4). Anything else is rejected.

    Directional allowlists (package §4): the registry contains types used
    in opposite directions, so each direction validates against its own
    allowlist — a host-only type on the guest channel (and vice versa) is
    rejected outright.
    """

    GUEST_READY = "guest_ready"
    LIFECYCLE_HEARTBEAT = "lifecycle_heartbeat"
    EVIDENCE_MANIFEST_SUBMITTED = "evidence_manifest_submitted"
    ARTIFACT_UPLOAD_REQUESTED = "artifact_upload_requested"
    RUN_CANCELLATION_RECEIVED = "run_cancellation_received"
    SHUTDOWN_REQUESTED = "shutdown_requested"
    GUEST_FAILURE_REPORTED = "guest_failure_reported"


GUEST_TO_HOST_MESSAGE_TYPES = frozenset(
    {
        GuestMessageType.GUEST_READY,
        GuestMessageType.LIFECYCLE_HEARTBEAT,
        GuestMessageType.EVIDENCE_MANIFEST_SUBMITTED,
        GuestMessageType.ARTIFACT_UPLOAD_REQUESTED,
        GuestMessageType.GUEST_FAILURE_REPORTED,
    }
)

HOST_TO_GUEST_MESSAGE_TYPES = frozenset(
    {
        GuestMessageType.RUN_CANCELLATION_RECEIVED,
        GuestMessageType.SHUTDOWN_REQUESTED,
    }
)


class GuestMessageV1(BaseModel):
    """One typed message on the guest/host channel."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    protocol_version: int = PROTOCOL_VERSION
    message_id: IdString
    attempt_id: IdString
    sandbox_id: IdString
    sequence_number: int = Field(ge=1)
    message_type: GuestMessageType
    sent_at: CanonicalTimestamp
    payload_digest: DigestString
    payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _payload_rules(self) -> GuestMessageV1:
        try:
            encoded = canonical_bytes(self.payload)
        except CanonicalizationError as exc:
            raise ProtocolError(f"payload not canonicalizable: {exc}") from exc
        if len(encoded) > MAX_PAYLOAD_BYTES:
            raise ProtocolError(
                f"payload exceeds {MAX_PAYLOAD_BYTES} bytes"
            )
        if not digest_matches(self.payload_digest, self.payload):
            raise ProtocolError("payload_digest does not match payload")
        return self

    def message_digest(self) -> str:
        return digest_of(self.model_dump(mode="json"))


def build_guest_message(
    *,
    message_id: str,
    attempt_id: str,
    sandbox_id: str,
    sequence_number: int,
    message_type: GuestMessageType,
    sent_at: str,
    payload: dict | None = None,
) -> GuestMessageV1:
    body = dict(payload or {})
    return GuestMessageV1(
        message_id=message_id,
        attempt_id=attempt_id,
        sandbox_id=sandbox_id,
        sequence_number=sequence_number,
        message_type=message_type,
        sent_at=sent_at,
        payload_digest=digest_of(body),
        payload=body,
    )


def frame_message(message: GuestMessageV1) -> bytes:
    """4-byte big-endian length prefix + canonical JSON bytes."""
    body = canonical_bytes(message.model_dump(mode="json"))
    if len(body) > MAX_MESSAGE_BYTES:
        raise ProtocolError(
            f"framed message exceeds {MAX_MESSAGE_BYTES} bytes"
        )
    return _FRAME_HEADER.pack(len(body)) + body


def frame_bytes(message: GuestMessageV1) -> bytes:
    """Alias of frame_message: the raw wire form (header + body)."""
    return frame_message(message)


def append_frame_mac(frame: bytes, mac_key: bytes) -> bytes:
    """Append the transport-layer HMAC trailer to a raw frame.

    The declared length covers ONLY the canonical body — the trailer is
    outside it, so the frozen inner framing is unchanged. Both endpoints
    are ours and the MAC is bound at capability bootstrap; a receiver
    that does not expect a trailer never sees one from a legitimate peer.
    """
    return frame + hmac.new(mac_key, frame, hashlib.sha256).digest()


def verify_frame_mac(data: bytes, mac_key: bytes) -> bytes:
    """Verify the MAC trailer and return the bare frame (header + body).

    Constant-time comparison. Trailing bytes after the trailer and
    truncated trailers are violations, not oddities.
    """
    if len(data) < _FRAME_HEADER.size + MAC_LENGTH:
        raise FrameMacError("frame too short for its MAC trailer")
    (length,) = _FRAME_HEADER.unpack_from(data, 0)
    body_end = _FRAME_HEADER.size + length
    if body_end + MAC_LENGTH > len(data):
        raise FrameMacError("frame body extends into the MAC trailer")
    tag = data[body_end : body_end + MAC_LENGTH]
    expected = hmac.new(mac_key, data[:body_end], hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise FrameMacError("frame MAC mismatch")
    if len(data) != body_end + MAC_LENGTH:
        raise FrameMacError("trailing bytes after frame MAC")
    return data[:body_end]


def _unpack_frame_header(data: bytes) -> int:
    """Validate the length prefix and return the declared body length."""
    if len(data) < _FRAME_HEADER.size:
        raise IncompleteFrame("incomplete frame header")
    (length,) = _FRAME_HEADER.unpack_from(data, 0)
    if length > MAX_MESSAGE_BYTES:
        raise ProtocolError(
            f"frame declares {length} bytes; limit is {MAX_MESSAGE_BYTES}"
        )
    return length


def parse_frame(data: bytes) -> GuestMessageV1:
    """Parse and structurally validate exactly ONE framed message.

    Strict by contract (package §4): the buffer must contain exactly one
    complete frame and nothing else. A valid frame followed by trailing
    bytes is REJECTED, never silently discarded; stream consumers that
    legitimately hold coalesced bytes use parse_frame_prefix.
    """
    length = _unpack_frame_header(data)
    body_end = _FRAME_HEADER.size + length
    if len(data) < body_end:
        raise ProtocolError("truncated frame")
    if len(data) > body_end:
        raise ProtocolError(
            f"trailing bytes after frame body "
            f"({len(data) - body_end} unexpected)"
        )
    body = data[_FRAME_HEADER.size:body_end]
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"frame is not valid JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise ProtocolError("frame must contain a JSON object")
    version = document.get("protocol_version")
    if version != PROTOCOL_VERSION:
        raise VersionMismatchError(
            f"peer protocol version {version!r} != {PROTOCOL_VERSION}"
        )
    try:
        return GuestMessageV1.model_validate(document)
    except Exception as exc:
        kind = str(exc)
        if "type=enum" in kind or "GuestMessageType" in kind:
            raise UnknownOperationError(f"unknown message type: {kind}") from exc
        raise ProtocolError(f"invalid message: {kind}") from exc


def parse_frame_prefix(data: bytes) -> tuple[GuestMessageV1, int]:
    """Parse ONE frame from the front of a stream buffer.

    Returns (message, consumed) where consumed is the exact number of
    bytes the frame occupied — the caller re-assembles whatever remains.
    Incomplete headers/bodies raise IncompleteFrame (wait for more bytes);
    every violation raises ProtocolError. The parser never ignores bytes
    it did not account for.
    """
    length = _unpack_frame_header(data)
    body_end = _FRAME_HEADER.size + length
    if len(data) < body_end:
        raise IncompleteFrame(
            f"incomplete frame body: have {len(data) - _FRAME_HEADER.size} "
            f"of {length} bytes"
        )
    message = parse_frame(data[:body_end])
    return message, body_end


class GuestProtocolSession:
    """Stateful verifier for one guest connection.

    Binds the session to one attempt + sandbox, enforces strictly
    increasing sequence numbers (gaps AND replays are errors), and rejects
    unknown operations. A compromised guest cannot widen this channel.
    """

    def __init__(self, *, attempt_id: str, sandbox_id: str):
        self.attempt_id = attempt_id
        self.sandbox_id = sandbox_id
        self._last_sequence = 0
        self.messages_received = 0

    def receive(self, data: bytes) -> GuestMessageV1:
        message = parse_frame(data)
        if message.attempt_id != self.attempt_id or message.sandbox_id != self.sandbox_id:
            raise BindingError(
                f"message bound to {message.attempt_id}/{message.sandbox_id}, "
                f"session expects {self.attempt_id}/{self.sandbox_id}"
            )
        if message.sequence_number <= self._last_sequence:
            raise SequenceError(
                f"sequence {message.sequence_number} is not newer than "
                f"{self._last_sequence} (gap or replay)"
            )
        if message.sequence_number != self._last_sequence + 1:
            raise SequenceError(
                f"sequence gap: expected {self._last_sequence + 1}, "
                f"got {message.sequence_number}"
            )
        self._last_sequence = message.sequence_number
        self.messages_received += 1
        return message

    @property
    def last_sequence(self) -> int:
        return self._last_sequence
