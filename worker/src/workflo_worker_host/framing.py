"""Bounded stream framing (package §6 "Vsock transport implementation").

The framing adapter is deliberately narrow: it turns a byte stream into
exact frames and back, under the frozen wire format (4-byte big-endian
length prefix + canonical JSON body, 1 MiB cap). Network sockets are
streams — one recv() NEVER corresponds to one protocol frame — so every
read goes through read_exact, and every write through send_all.

Responsibilities (and nothing else):
- read_exact / send_all: exact byte counts over short reads/writes;
- recv_frame: header cap check, body reassembly, optional HMAC trailer;
- MessageFramer: seal/open frames with a capability-derived MAC.

Lifecycle logic lives in the sessions and the manager, never here.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from collections.abc import Callable

from workflo_worker_host.protocol import (
    MAC_LENGTH,
    MAX_MESSAGE_BYTES,
    FrameMacError,
    ProtocolError,
)

__all__ = [
    "FrameError",
    "MessageFramer",
    "read_exact",
    "recv_frame",
    "send_all",
]

_FRAME_HEADER = struct.Struct(">I")
_MAX_EMPTY_READS = 4096  # a peer that returns b"" without EOF is broken


class FrameError(ProtocolError):
    """A framing-level failure (EOF mid-frame, stalled writer)."""


def read_exact(read: Callable[[int], bytes], count: int) -> bytes:
    """Read EXACTLY ``count`` bytes from a stream read callable.

    Handles short reads transparently. EOF before the frame is complete
    is a hard error — a half-read frame is a broken or hostile peer, and
    partial trust is no trust.
    """
    if count == 0:
        return b""
    parts: list[bytes] = []
    remaining = count
    empty_reads = 0
    while remaining > 0:
        chunk = read(remaining)
        if not chunk:
            empty_reads += 1
            if empty_reads > _MAX_EMPTY_READS:
                raise FrameError(
                    f"peer returned empty reads without EOF; {remaining} "
                    "bytes still outstanding"
                )
            raise FrameError(
                f"EOF after {count - remaining} of {count} expected bytes "
                "(truncated frame)"
            )
        empty_reads = 0
        parts.append(chunk[:remaining])
        remaining -= min(len(chunk), remaining)
    return b"".join(parts)


def send_all(write: Callable[[bytes | memoryview], int], data: bytes) -> None:
    """Write ALL of ``data``, tolerating short writes (backpressure)."""
    view = memoryview(data)
    total = len(view)
    sent = 0
    stalled = 0
    while sent < total:
        accepted = write(view[sent:])
        if accepted <= 0:
            stalled += 1
            if stalled > _MAX_EMPTY_READS:
                raise FrameError(
                    f"writer stalled: {total - sent} of {total} bytes "
                    "unsent with no progress"
                )
            continue
        stalled = 0
        sent += accepted


def recv_frame(read: Callable[[int], bytes], *, mac_key: bytes | None = None) -> bytes:
    """Read one complete raw frame from the stream.

    Without ``mac_key``: returns header + body exactly as framed.
    With ``mac_key``: additionally reads and verifies the HMAC trailer
    (constant-time) and returns the bare frame. Tampering, missing or
    truncated trailers, and trailing bytes after the trailer all fail
    closed.
    """
    header = read_exact(read, _FRAME_HEADER.size)
    (length,) = _FRAME_HEADER.unpack(header)
    if length > MAX_MESSAGE_BYTES:
        raise ProtocolError(
            f"frame declares {length} bytes; limit is {MAX_MESSAGE_BYTES}"
        )
    body = read_exact(read, length)
    frame = header + body
    if mac_key is None:
        return frame
    tag = read_exact(read, MAC_LENGTH)
    expected = hmac.new(mac_key, frame, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise FrameMacError("frame MAC mismatch")
    return frame


class MessageFramer:
    """Frame seal/open for one direction of one session.

    ``seal`` appends the MAC trailer when a key is bound; ``open`` strips
    it after verification. The same derived session key is shared by both
    endpoints of the control channel (capability-derived; see
    workflo_worker_host.capability.derive_session_key).
    """

    def __init__(self, mac_key: bytes | None = None):
        if mac_key is not None and len(mac_key) < 32:
            raise ValueError("session MAC key must be at least 256 bits")
        self._mac_key = mac_key

    @property
    def authenticated(self) -> bool:
        return self._mac_key is not None

    def seal(self, frame: bytes) -> bytes:
        if self._mac_key is None:
            return frame
        return frame + hmac.new(
            self._mac_key, frame, hashlib.sha256
        ).digest()

    def open(self, data: bytes) -> bytes:
        if self._mac_key is None:
            if len(data) < _FRAME_HEADER.size:
                raise FrameError("frame too short for header")
            (length,) = _FRAME_HEADER.unpack_from(data, 0)
            if len(data) != _FRAME_HEADER.size + length:
                raise FrameError(
                    "unauthenticated frame must be exactly one frame"
                )
            return data
        return recv_frame(_chunk_reader(data), mac_key=self._mac_key)


def _chunk_reader(data: bytes) -> Callable[[int], bytes]:
    """Adapt an in-memory buffer to the recv_frame read callable."""
    state = {"pos": 0}

    def read(limit: int) -> bytes:
        start = state["pos"]
        if start >= len(data):
            return b""
        end = min(start + limit, len(data))
        state["pos"] = end
        return data[start:end]

    return read
