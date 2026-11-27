"""Capability security tests (package §4/§5): replay, authenticity, proof.

The host must atomically consume a capability for one attempt (one-time
use), verify a challenge-response proof of possession with constant-time
comparison, and derive the channel MAC key from the one-time secret.
Digests alone are not authentication; these tests pin the difference.
"""

from __future__ import annotations

import secrets

import pytest
from workflo_schema.contracts.common import utc_now_ms

from workflo_worker_host.capability import (
    CapabilityError,
    CapabilityExpiredError,
    CapabilityIssue,
    CapabilityReplayError,
    ConsumeOnceRegistry,
    capability_verifier,
    compute_challenge_proof,
    derive_session_key,
    issue_guest_capability,
    verify_challenge_proof,
)
from workflo_worker_host.guest_supervisor import GuestCapabilityV1

POLICY = "sha256:" + "ab" * 32


def _issue(**overrides) -> CapabilityIssue:
    values = {
        "attempt_id": "attempt-1",
        "sandbox_id": "sbx-1",
        "policy_digest": POLICY,
        "allowed_operations": ("tests.execute", "evidence.submit"),
        "ttl_seconds": 300,
        "issued_by": "control-plane-1",
    }
    values.update(overrides)
    return issue_guest_capability(**values)


# -- issuance -------------------------------------------------------------


def test_issuance_generates_random_id_and_256_bit_secret():
    first, second = _issue(), _issue()
    assert first.capability.capability_id != second.capability.capability_id
    assert first.secret_hex != second.secret_hex
    assert len(bytes.fromhex(first.secret_hex)) == 32


def test_issued_capability_binds_attempt_sandbox_policy_expiry():
    issue = _issue()
    cap = issue.capability
    assert isinstance(cap, GuestCapabilityV1)
    assert cap.attempt_id == "attempt-1"
    assert cap.sandbox_id == "sbx-1"
    assert cap.policy_digest == POLICY
    assert cap.expires_at > cap.issued_at


def test_ttl_bounded():
    with pytest.raises(CapabilityError):
        _issue(ttl_seconds=0)
    with pytest.raises(CapabilityError):
        _issue(ttl_seconds=3601)


# -- consume-once (package §4: "Capability one-time use") -----------------


def test_consume_once_then_duplicate_rejected():
    registry = ConsumeOnceRegistry()
    issue = _issue()
    record = registry.consume(issue.capability.capability_id, "attempt-1")
    assert record.capability_id == issue.capability.capability_id
    with pytest.raises(CapabilityReplayError):
        registry.consume(issue.capability.capability_id, "attempt-1")


def test_consume_is_scoped_to_attempt():
    """Same capability_id under a different attempt is still a distinct
    key; but a capability bound to attempt-1 can never be consumed for
    attempt-2 because binding checks run first. The registry itself keys
    on (capability_id, attempt_id) per the package."""
    registry = ConsumeOnceRegistry()
    registry.consume("cap-x", "attempt-1")
    # distinct key: allowed by the registry; binding validation upstream
    # refuses the mismatch before consumption is ever reached.
    registry.consume("cap-x", "attempt-2")
    assert registry.is_consumed("cap-x", "attempt-1")
    assert registry.is_consumed("cap-x", "attempt-2")


def test_replay_detection_survives_many_deliveries():
    registry = ConsumeOnceRegistry()
    issue = _issue()
    registry.consume(issue.capability.capability_id, "attempt-1")
    for _ in range(3):
        with pytest.raises(CapabilityReplayError):
            registry.consume(issue.capability.capability_id, "attempt-1")


def test_expired_capability_refused_at_issue_time_check():
    issue = _issue(ttl_seconds=300)
    assert not capability_verifier.expired(issue.capability, now_ms=issue.capability.expires_at)
    with pytest.raises(CapabilityExpiredError):
        capability_verifier.expired(
            issue.capability, now_ms="2099-01-01T00:00:00.000Z", raise_on_expired=True
        )


# -- challenge-response proof (package §5 step 6) -------------------------


def test_proof_round_trip_constant_time_verify():
    issue = _issue()
    nonce = secrets.token_hex(32)
    proof = compute_challenge_proof(
        issue.secret_hex,
        nonce=nonce,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="vsock-cid-42",
    )
    assert verify_challenge_proof(
        issue.secret_hex,
        proof,
        nonce=nonce,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="vsock-cid-42",
    )


def test_proof_rejects_wrong_nonce():
    issue = _issue()
    proof = compute_challenge_proof(
        issue.secret_hex,
        nonce=secrets.token_hex(32),
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="s1",
    )
    assert not verify_challenge_proof(
        issue.secret_hex,
        proof,
        nonce=secrets.token_hex(32),
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="s1",
    )


def test_proof_rejects_wrong_binding_fields():
    issue = _issue()
    nonce = secrets.token_hex(32)
    proof = compute_challenge_proof(
        issue.secret_hex,
        nonce=nonce,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="s1",
    )
    for override in (
        {"attempt_id": "attempt-other"},
        {"sandbox_id": "sbx-other"},
        {"policy_digest": "sha256:" + "ff" * 32},
        {"session_id": "s2"},
    ):
        kwargs = {
            "nonce": nonce,
            "attempt_id": "attempt-1",
            "sandbox_id": "sbx-1",
            "policy_digest": POLICY,
            "session_id": "s1",
        }
        kwargs.update(override)
        assert not verify_challenge_proof(issue.secret_hex, proof, **kwargs)


def test_proof_rejects_tampered_and_malformed_proof():
    issue = _issue()
    nonce = secrets.token_hex(32)
    proof = compute_challenge_proof(
        issue.secret_hex,
        nonce=nonce,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="s1",
    )
    tampered = ("0" if proof[0] != "0" else "1") + proof[1:]
    assert not verify_challenge_proof(issue.secret_hex, tampered, nonce=nonce,
                                      attempt_id="attempt-1", sandbox_id="sbx-1",
                                      policy_digest=POLICY, session_id="s1")
    with pytest.raises(CapabilityError):
        verify_challenge_proof(issue.secret_hex, "not-hex", nonce=nonce,
                               attempt_id="attempt-1", sandbox_id="sbx-1",
                               policy_digest=POLICY, session_id="s1")
    with pytest.raises(CapabilityError):
        verify_challenge_proof(issue.secret_hex, "aa", nonce=nonce,
                               attempt_id="attempt-1", sandbox_id="sbx-1",
                               policy_digest=POLICY, session_id="s1")


def test_wrong_secret_never_verifies():
    issue = _issue()
    nonce = secrets.token_hex(32)
    proof = compute_challenge_proof(
        issue.secret_hex,
        nonce=nonce,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        policy_digest=POLICY,
        session_id="s1",
    )
    other = secrets.token_hex(32)
    assert not verify_challenge_proof(other, proof, nonce=nonce,
                                      attempt_id="attempt-1", sandbox_id="sbx-1",
                                      policy_digest=POLICY, session_id="s1")


# -- session key derivation ----------------------------------------------


def test_session_key_deterministic_per_binding_and_distinct_across():
    issue = _issue()
    kwargs = {
        "attempt_id": "attempt-1",
        "sandbox_id": "sbx-1",
        "capability_id": issue.capability.capability_id,
    }
    key_a = derive_session_key(issue.secret_hex, **kwargs)
    key_b = derive_session_key(issue.secret_hex, **kwargs)
    assert key_a == key_b
    assert len(key_a) == 32

    other_sandbox = derive_session_key(
        issue.secret_hex,
        attempt_id="attempt-1",
        sandbox_id="sbx-2",
        capability_id=issue.capability.capability_id,
    )
    assert other_sandbox != key_a

    other_secret = derive_session_key(
        secrets.token_hex(32), **kwargs
    )
    assert other_secret != key_a


def test_session_key_never_equals_raw_secret():
    issue = _issue()
    key = derive_session_key(
        issue.secret_hex,
        attempt_id="attempt-1",
        sandbox_id="sbx-1",
        capability_id=issue.capability.capability_id,
    )
    assert key != bytes.fromhex(issue.secret_hex)


# -- verifier record (protected storage carries a verifier, not the wire) --


def test_capability_digest_is_stable_and_binds_all_fields():
    issue = _issue()
    cap = issue.capability
    again = GuestCapabilityV1(
        capability_id=cap.capability_id,
        attempt_id=cap.attempt_id,
        sandbox_id=cap.sandbox_id,
        policy_digest=cap.policy_digest,
        allowed_operations=cap.allowed_operations,
        issued_at=cap.issued_at,
        expires_at=cap.expires_at,
    )
    assert cap.digest() == again.digest()
    altered = GuestCapabilityV1(
        capability_id=cap.capability_id,
        attempt_id="attempt-other",
        sandbox_id=cap.sandbox_id,
        policy_digest=cap.policy_digest,
        allowed_operations=cap.allowed_operations,
        issued_at=cap.issued_at,
        expires_at=cap.expires_at,
    )
    assert cap.digest() != altered.digest()


def test_registry_timestamps_and_reason_recorded():
    registry = ConsumeOnceRegistry(now_fn=lambda: utc_now_ms())
    issue = _issue()
    record = registry.consume(
        issue.capability.capability_id, "attempt-1", reason="guest_ready_verified"
    )
    assert record.reason == "guest_ready_verified"
    assert record.consumed_at == utc_now_ms()
