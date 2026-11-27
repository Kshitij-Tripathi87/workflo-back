"""Capability bootstrap and one-time enforcement (package §5).

The host issues a cryptographically random, attempt-bound capability
with a one-time secret; the guest proves POSSESSION of that secret via
a challenge-response HMAC over the host nonce plus attempt/sandbox/
policy/session identity; the host verifies with constant-time comparison
and atomically CONSUMES the capability before marking the channel ready.

A payload digest is not authentication — anyone can recompute a digest.
The secret is: the capability secret never travels in logs, command
lines, environment variables, or evidence; only its digest and proof do.
"""

from __future__ import annotations

import binascii
import hashlib
import hmac as hmac_module
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC

from pydantic import BaseModel, ConfigDict, Field
from workflo_schema.contracts.canonical import canonical_bytes
from workflo_schema.contracts.common import (
    SCHEMA_VERSION,
    CanonicalTimestamp,
    IdString,
    utc_now_ms,
)

from workflo_worker_host.guest_supervisor import GuestCapabilityV1

__all__ = [
    "PROOF_LENGTH_HEX",
    "BootstrapEnvelopeV1",
    "CapabilityError",
    "CapabilityExpiredError",
    "CapabilityIssue",
    "CapabilityReplayError",
    "ConsumeOnceRegistry",
    "ConsumeRecord",
    "capability_verifier",
    "compute_challenge_proof",
    "derive_session_key",
    "issue_guest_capability",
    "verify_challenge_proof",
]

_PROOF_LABEL = "workflo/capability-challenge/v1"
_SESSION_KEY_LABEL = "workflo/vsock-session-key/v1"
PROOF_LENGTH_HEX = 64  # HMAC-SHA256 hex
_NONCE_HEX_LENGTH = 64  # 256-bit host nonce


class BootstrapEnvelopeV1(BaseModel):
    """The single bounded bootstrap envelope (package §5 step 4).

    Delivered host→guest over the per-sandbox vsock connection BEFORE any
    project work. Carries the host nonce, the one-time secret, and the
    session identity the guest must prove possession against. extra=forbid:
    the envelope is exactly these fields and nothing else.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    nonce: str = Field(pattern=rf"^[0-9a-f]{{{_NONCE_HEX_LENGTH}}}$")
    secret_hex: str = Field(pattern=r"^[0-9a-f]{64}$")
    session_id: IdString


class CapabilityError(RuntimeError):
    """Capability bootstrap failed; the attempt cannot become ready."""


class CapabilityReplayError(CapabilityError):
    """The capability was already consumed: a duplicate delivery."""


class CapabilityExpiredError(CapabilityError):
    """The capability is past its expiry."""


@dataclass(frozen=True)
class CapabilityIssue:
    """What the host holds after issuing: the capability plus its secret.

    ``secret_hex`` is the one-time bootstrap secret. It lives ONLY in
    protected host storage and is destroyed after consumption; it never
    enters logs, evidence, command lines, or environment variables.
    """

    capability: GuestCapabilityV1
    secret_hex: str

    @property
    def capability_digest(self) -> str:
        return self.capability.digest()


@dataclass(frozen=True)
class ConsumeRecord:
    """The durable consume-once record."""

    capability_id: str
    attempt_id: str
    consumed_at: CanonicalTimestamp
    reason: str


def issue_guest_capability(
    *,
    attempt_id: str,
    sandbox_id: str,
    policy_digest: str,
    allowed_operations: tuple[str, ...],
    ttl_seconds: int,
    issued_by: str,
    now_fn: Callable[[], str] = utc_now_ms,
) -> CapabilityIssue:
    """Issue one capability: random id, 256-bit one-time secret, bounded TTL."""
    if not 0 < ttl_seconds <= 3600:
        raise CapabilityError(
            f"capability ttl_seconds must be within (0, 3600]; got {ttl_seconds}"
        )
    issued_at = now_fn()
    expires_at = _shift(issued_at, ttl_seconds)
    capability = GuestCapabilityV1(
        capability_id=f"cap-{secrets.token_hex(12)}",
        attempt_id=attempt_id,
        sandbox_id=sandbox_id,
        policy_digest=policy_digest,
        allowed_operations=tuple(allowed_operations),
        issued_at=issued_at,
        expires_at=expires_at,
    )
    secret = secrets.token_bytes(32)
    return CapabilityIssue(capability=capability, secret_hex=secret.hex())


def _shift(timestamp: str, seconds: int) -> CanonicalTimestamp:
    from datetime import datetime, timedelta

    dt = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
        tzinfo=UTC
    )
    shifted = dt + timedelta(seconds=seconds)
    return shifted.strftime("%Y-%m-%dT%H:%M:%S.") + (
        f"{shifted.microsecond // 1000:03d}Z"
    )


class ConsumeOnceRegistry:
    """Host-side durable consume-once state.

    Keyed by (capability_id, attempt_id) per the package. ``consume`` is
    the atomic check-and-set: the first call records and returns; any
    later call for the same key raises CapabilityReplayError. Expiry and
    revocation remain host-authoritative (package §5).
    """

    def __init__(self, now_fn: Callable[[], str] = utc_now_ms):
        self._records: dict[tuple[str, str], ConsumeRecord] = {}
        self._now = now_fn

    def consume(
        self,
        capability_id: str,
        attempt_id: str,
        *,
        reason: str = "consumed",
    ) -> ConsumeRecord:
        key = (capability_id, attempt_id)
        if key in self._records:
            raise CapabilityReplayError(
                f"capability {capability_id} for attempt {attempt_id} was "
                f"already consumed at {self._records[key].consumed_at}; "
                "duplicate delivery rejected"
            )
        record = ConsumeRecord(
            capability_id=capability_id,
            attempt_id=attempt_id,
            consumed_at=self._now(),
            reason=reason,
        )
        self._records[key] = record
        return record

    def is_consumed(self, capability_id: str, attempt_id: str) -> bool:
        return (capability_id, attempt_id) in self._records


class _CapabilityVerifier:
    """Expiry checking with explicit, safely-logged decisions."""

    def expired(
        self,
        capability: GuestCapabilityV1,
        *,
        now_ms: str,
        raise_on_expired: bool = False,
    ) -> bool:
        is_expired = now_ms > capability.expires_at
        if is_expired and raise_on_expired:
            raise CapabilityExpiredError(
                f"capability {capability.capability_id} expired at "
                f"{capability.expires_at}"
            )
        return is_expired


capability_verifier = _CapabilityVerifier()


def _proof_message(
    *,
    nonce: str,
    attempt_id: str,
    sandbox_id: str,
    policy_digest: str,
    session_id: str,
) -> bytes:
    return canonical_bytes(
        {
            "label": _PROOF_LABEL,
            "nonce": nonce,
            "attempt_id": attempt_id,
            "sandbox_id": sandbox_id,
            "policy_digest": policy_digest,
            "session_id": session_id,
        }
    )


def compute_challenge_proof(
    secret_hex: str,
    *,
    nonce: str,
    attempt_id: str,
    sandbox_id: str,
    policy_digest: str,
    session_id: str,
) -> str:
    """Guest-side proof of possession: HMAC-SHA256 over the host nonce
    plus attempt/sandbox/policy/session identity using the one-time
    secret (package §5 step 6)."""
    key = bytes.fromhex(secret_hex)
    message = _proof_message(
        nonce=nonce,
        attempt_id=attempt_id,
        sandbox_id=sandbox_id,
        policy_digest=policy_digest,
        session_id=session_id,
    )
    return hmac_module.new(key, message, hashlib.sha256).hexdigest()


def verify_challenge_proof(
    secret_hex: str,
    proof_hex: str,
    *,
    nonce: str,
    attempt_id: str,
    sandbox_id: str,
    policy_digest: str,
    session_id: str,
) -> bool:
    """Host-side constant-time verification of the guest's proof."""
    if not isinstance(proof_hex, str):
        return False
    try:
        proof = bytes.fromhex(proof_hex)
    except (ValueError, binascii.Error):
        raise CapabilityError("challenge proof is not valid hex") from None
    if len(proof) != PROOF_LENGTH_HEX // 2:
        raise CapabilityError(
            f"challenge proof must be {PROOF_LENGTH_HEX} hex characters"
        )
    key = bytes.fromhex(secret_hex)
    message = _proof_message(
        nonce=nonce,
        attempt_id=attempt_id,
        sandbox_id=sandbox_id,
        policy_digest=policy_digest,
        session_id=session_id,
    )
    expected = hmac_module.new(key, message, hashlib.sha256).digest()
    return hmac_module.compare_digest(proof, expected)


def derive_session_key(
    secret_hex: str,
    *,
    attempt_id: str,
    sandbox_id: str,
    capability_id: str,
) -> bytes:
    """Capability-derived MAC key for the control channel.

    Domain-separated from the challenge proof; bound to the exact
    attempt/sandbox/capability so a key from one session never
    authenticates another.
    """
    key = bytes.fromhex(secret_hex)
    message = canonical_bytes(
        {
            "label": _SESSION_KEY_LABEL,
            "attempt_id": attempt_id,
            "sandbox_id": sandbox_id,
            "capability_id": capability_id,
        }
    )
    return hmac_module.new(key, message, hashlib.sha256).digest()
