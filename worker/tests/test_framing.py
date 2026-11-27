"""Stream framing tests (package §6): streams are not message boundaries.

Every case the Gate B package names for the transport adapter:
fragmented header, fragmented body, coalesced frames, zero-length and
oversized frames, invalid UTF-8/JSON, truncated EOF, slow peer, short
writes, and MAC-protected frames (tamper rejected). Uses in-memory
stream doubles so these run on any platform; the real AF_VSOCK socket
adapters reuse the same functions (Linux-gated integration).
"""

from __future__ import annotations

import hashlib
import itertools
import struct

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.framing import (
    FrameError,
    MessageFramer,
    read_exact,
    recv_frame,
    send_all,
)
from workflo_worker_host.protocol import (
    MAC_LENGTH,
    MAX_MESSAGE_BYTES,
    ProtocolError,
    build_guest_message,
    frame_message,
    parse_frame,
)

ATTEMPT = "attempt-1"
SANDBOX = "sbx-1"


def _frame(seq: int = 1) -> bytes:
    return frame_message(
        build_guest_message(
            message_id=f"msg-{seq}",
            attempt_id=ATTEMPT,
            sandbox_id=SANDBOX,
            sequence_number=seq,
            message_type=__import__(
                "workflo_worker_host.protocol", fromlist=["GuestMessageType"]
            ).GuestMessageType.GUEST_READY,
            sent_at=utc_now_ms(),
            payload={},
        )
    )


class MemoryStream:
    """A deterministic byte source consumed in caller-chosen chunks."""

    def __init__(self, data: bytes, chunk_sizes=None):
        self._buffer = data
        self._pos = 0
        self._chunks = itertools.cycle(chunk_sizes) if chunk_sizes else None
        self.reads = 0

    def recv(self, limit: int) -> bytes:
        self.reads += 1
        if self._pos >= len(self._buffer):
            return b""  # EOF
        size = next(self._chunks) if self._chunks else limit
        # A real recv() never returns more than the caller asked for.
        size = min(size, limit)
        end = min(self._pos + size, len(self._buffer))
        chunk = self._buffer[self._pos : end]
        self._pos = end
        return chunk


class SlowWriter:
    """A writer that accepts fewer bytes than requested (backpressure)."""

    def __init__(self):
        self.buffer = b""
        self.writes = 0

    def send(self, data: bytes) -> int:
        self.writes += 1
        accepted = max(1, len(data) // 2) if len(data) > 1 else len(data)
        self.buffer += data[:accepted]
        return accepted


def _collect(readable) -> bytes:
    """recv_frame until EOF; returns everything received."""
    parts = []
    while True:
        try:
            parts.append(recv_frame(readable.recv))
        except FrameError as exc:
            assert "EOF" in str(exc)
            break
    return b"".join(parts)


# -- read_exact -----------------------------------------------------------


def test_read_exact_assembles_fragmented_header():
    stream = MemoryStream(_frame(1), chunk_sizes=[1])  # 1 byte per read
    assert read_exact(stream.recv, 4) == _frame(1)[:4]


def test_read_exact_raises_on_eof_mid_frame():
    stream = MemoryStream(b"\x00\x00")
    with pytest.raises(FrameError, match="EOF"):
        read_exact(stream.recv, 4)


def test_read_exact_zero_count_is_empty():
    stream = MemoryStream(b"")
    assert read_exact(stream.recv, 0) == b""


# -- recv_frame -----------------------------------------------------------


def test_fragmented_body_reassembled_across_many_reads():
    stream = MemoryStream(_frame(1), chunk_sizes=[3])
    raw = recv_frame(stream.recv)
    assert parse_frame(raw).sequence_number == 1
    assert stream.reads > 10  # genuinely fragmented


def test_coalesced_frames_recovered_in_sequence():
    buffer = _frame(1) + _frame(2) + _frame(3)
    stream = MemoryStream(buffer)
    messages = []
    while True:
        try:
            messages.append(parse_frame(recv_frame(stream.recv)))
        except FrameError:
            break
    assert [m.sequence_number for m in messages] == [1, 2, 3]


def test_oversized_declared_length_fails_before_body_read():
    bogus = struct.pack(">I", MAX_MESSAGE_BYTES + 1) + b"x" * 16
    stream = MemoryStream(bogus)
    with pytest.raises(ProtocolError, match="limit"):
        recv_frame(stream.recv)


def test_truncated_eof_mid_body_raises():
    raw = _frame(1)
    stream = MemoryStream(raw[:-5])
    with pytest.raises(FrameError, match="EOF"):
        recv_frame(stream.recv)


def test_invalid_json_body_raises_on_parse_not_on_framing():
    stream = MemoryStream(struct.pack(">I", 4) + b"\xff\xfe\xfd\xfc")
    raw = recv_frame(stream.recv)  # framing succeeds; bytes are bytes
    with pytest.raises(ProtocolError):
        parse_frame(raw)


def test_slow_peer_one_byte_at_a_time_still_delivers():
    stream = MemoryStream(_frame(1), chunk_sizes=[1])
    assert parse_frame(recv_frame(stream.recv)).sequence_number == 1


# -- send_all / short writes ---------------------------------------------


def test_send_all_survives_backpressure():
    writer = SlowWriter()
    expected = _frame(1) * 3  # one timestamp; bytes compared must match
    send_all(writer.send, expected)
    assert writer.buffer == expected
    assert writer.writes > 3


def test_send_all_raises_when_writer_stalls_forever():
    def stuck(data: bytes) -> int:
        return 0  # accepts nothing, forever

    with pytest.raises(FrameError, match="stalled"):
        send_all(stuck, b"x" * 16)


# -- MessageFramer (authenticated) ----------------------------------------


KEY = hashlib.sha256(b"test-session-key").digest()


def test_framer_round_trip_with_mac():
    framer = MessageFramer(mac_key=KEY)
    wire = framer.seal(_frame(1))
    assert len(wire) == len(_frame(1)) + MAC_LENGTH
    stream = MemoryStream(wire)
    raw = recv_frame(stream.recv, mac_key=KEY)
    assert parse_frame(raw).sequence_number == 1


def test_framer_tampered_body_rejected():
    framer = MessageFramer(mac_key=KEY)
    wire = bytearray(framer.seal(_frame(1)))
    wire[10] ^= 0xFF
    stream = MemoryStream(bytes(wire))
    with pytest.raises(ProtocolError, match="MAC"):
        recv_frame(stream.recv, mac_key=KEY)


def test_framer_missing_mac_rejected_when_key_bound():
    stream = MemoryStream(_frame(1))  # no trailer
    with pytest.raises(FrameError, match="EOF"):
        recv_frame(stream.recv, mac_key=KEY)


def test_framer_truncated_mac_rejected():
    framer = MessageFramer(mac_key=KEY)
    wire = framer.seal(_frame(1))[:-4]
    stream = MemoryStream(wire)
    with pytest.raises(FrameError, match="EOF"):
        recv_frame(stream.recv, mac_key=KEY)


def test_framer_junk_after_mac_breaks_the_next_frame_read():
    """On a stream, bytes after one frame belong to the next read; junk
    there must fail the FOLLOWING frame, never be silently ignored."""
    framer = MessageFramer(mac_key=KEY)
    wire = framer.seal(_frame(1)) + b"\x00"
    stream = MemoryStream(wire)
    assert parse_frame(recv_frame(stream.recv, mac_key=KEY)).sequence_number == 1
    with pytest.raises(ProtocolError):
        recv_frame(stream.recv, mac_key=KEY)


def test_framer_without_key_is_plain_framing():
    framer = MessageFramer()
    stream = MemoryStream(_frame(1))
    raw = recv_frame(stream.recv)
    assert raw == _frame(1)
    sealed = framer.seal(_frame(1))
    assert sealed == _frame(1)


def test_framer_sealed_stream_round_trips_multi_frame():
    framer = MessageFramer(mac_key=KEY)
    wire = framer.seal(_frame(1)) + framer.seal(_frame(2))
    stream = MemoryStream(wire)
    seen = []
    while True:
        try:
            seen.append(parse_frame(recv_frame(stream.recv, mac_key=KEY)))
        except FrameError:
            break
    assert [m.sequence_number for m in seen] == [1, 2]
