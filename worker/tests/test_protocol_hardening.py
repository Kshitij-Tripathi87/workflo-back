"""P3.1 hardening tests: direction allowlists + strict frame parsing.

Covers the Gate B package (docs/release/WORKFLO_PHASE3_GATEB_AND_
PHASE4_EXECUTION_PACKAGE.md §4): a parse must consume exactly one frame,
trailing bytes must never be silently discarded, and message types used
in opposite directions must be rejected on the wrong channel.
"""

from __future__ import annotations

import struct

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.protocol import (
    GUEST_TO_HOST_MESSAGE_TYPES,
    HOST_TO_GUEST_MESSAGE_TYPES,
    GuestMessageType,
    GuestProtocolSession,
    ProtocolError,
    build_guest_message,
    frame_message,
    parse_frame,
    parse_frame_prefix,
)

ATTEMPT = "attempt-1"
SANDBOX = "sbx-1"


def _msg(seq: int = 1, kind: GuestMessageType = GuestMessageType.GUEST_READY, **overrides):
    values = {
        "message_id": f"msg-{seq}",
        "attempt_id": ATTEMPT,
        "sandbox_id": SANDBOX,
        "sequence_number": seq,
        "message_type": kind,
        "sent_at": utc_now_ms(),
        "payload": {},
    }
    values.update(overrides)
    return build_guest_message(**values)


# -- direction allowlists -------------------------------------------------


def test_direction_allowlists_partition_the_registry():
    registry = set(GuestMessageType)
    assert GUEST_TO_HOST_MESSAGE_TYPES | HOST_TO_GUEST_MESSAGE_TYPES == registry
    assert not (GUEST_TO_HOST_MESSAGE_TYPES & HOST_TO_GUEST_MESSAGE_TYPES)


def test_host_to_guest_types_are_excluded_from_guest_channel():
    assert GuestMessageType.RUN_CANCELLATION_RECEIVED in HOST_TO_GUEST_MESSAGE_TYPES
    assert GuestMessageType.SHUTDOWN_REQUESTED in HOST_TO_GUEST_MESSAGE_TYPES
    assert GuestMessageType.GUEST_READY in GUEST_TO_HOST_MESSAGE_TYPES
    assert GuestMessageType.GUEST_READY not in HOST_TO_GUEST_MESSAGE_TYPES


# -- strict frame parsing (package §4 "Frame parsing") --------------------


def test_parse_frame_rejects_trailing_bytes_instead_of_discarding():
    """parse_frame must parse exactly one frame; a valid frame followed by
    extra bytes is a violation, never a silent discard."""
    raw = frame_message(_msg(1)) + b"garbage"
    with pytest.raises(ProtocolError, match="trailing"):
        parse_frame(raw)


def test_parse_frame_prefix_returns_consumed_byte_count():
    raw = frame_message(_msg(1))
    buffer = raw + frame_message(_msg(2)) + b"\x00"  # coalesced + partial junk
    message, consumed = parse_frame_prefix(buffer)
    assert message.sequence_number == 1
    assert consumed == len(raw)
    # The remainder is still parseable: coalesced frames survive.
    message2, consumed2 = parse_frame_prefix(buffer[consumed:])
    assert message2.sequence_number == 2
    assert consumed2 == len(frame_message(_msg(2)))


def test_parse_frame_prefix_flags_incomplete_body():
    raw = frame_message(_msg(1))
    with pytest.raises(Exception, match="incomplete"):
        parse_frame_prefix(raw[:-1])


def test_parse_frame_prefix_flags_incomplete_header():
    with pytest.raises(Exception, match="incomplete"):
        parse_frame_prefix(b"\x00\x00")


def test_zero_length_frame_rejected_by_parse():
    with pytest.raises(ProtocolError):
        parse_frame(struct.pack(">I", 0))


def test_declared_length_above_cap_rejected_by_prefix_parser():
    with pytest.raises(ProtocolError, match="limit"):
        parse_frame_prefix(struct.pack(">I", 2**31) + b"x" * 8)


def test_invalid_utf8_frame_rejected():
    with pytest.raises(ProtocolError):
        parse_frame(struct.pack(">I", 4) + b"\xff\xfe\xfd\xfc")


def test_coalesced_frames_parse_in_order_via_prefix():
    buffer = frame_message(_msg(1)) + frame_message(_msg(2)) + frame_message(_msg(3))
    seen = []
    while buffer:
        message, consumed = parse_frame_prefix(buffer)
        seen.append(message.sequence_number)
        buffer = buffer[consumed:]
    assert seen == [1, 2, 3]


def test_existing_session_semantics_survive_strict_parsing():
    session = GuestProtocolSession(attempt_id=ATTEMPT, sandbox_id=SANDBOX)
    message = session.receive(frame_message(_msg(1)))
    assert message.message_type is GuestMessageType.GUEST_READY
    assert session.last_sequence == 1
