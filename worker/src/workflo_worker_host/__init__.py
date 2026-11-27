"""Host-side microVM sandbox manager (Phase 3 — brief §7, ADR-0022).

The execution plane's trusted host: typed provisioning, pinned
Firecracker/jailer, narrow guest protocol, default-deny egress, and
independent teardown verification. No fallback backends.
"""

from workflo_worker_host.admission import (
    HostProbeError,
    PinnedRuntime,
    WorkerCapabilities,
    check_eligibility,
    probe_capabilities,
)
from workflo_worker_host.assignment import (
    AssignmentError,
    GuestImageV1,
    ResourceLimitsV1,
    SandboxAssignmentV1,
    constant_time_equals,
)
from workflo_worker_host.guest_supervisor import (
    GuestCapabilityV1,
    GuestIdentityError,
    GuestSupervisor,
    SupervisorState,
)
from workflo_worker_host.manager import (
    FirecrackerClient,
    ProvisionError,
    SandboxHandle,
    SandboxManager,
    SandboxState,
    TeardownProbeSet,
    build_jailer_argv,
    build_vm_config,
)
from workflo_worker_host.network import (
    ALWAYS_BLOCKED,
    EgressPolicyError,
    EgressVerdict,
    build_nftables_ruleset,
    validate_policy,
)
from workflo_worker_host.protocol import (
    MAX_MESSAGE_BYTES,
    MAX_PAYLOAD_BYTES,
    PROTOCOL_VERSION,
    BindingError,
    GuestMessageType,
    GuestMessageV1,
    GuestProtocolSession,
    ProtocolError,
    SequenceError,
    UnknownOperationError,
    VersionMismatchError,
    build_guest_message,
    frame_message,
    parse_frame,
)

__all__ = [
    "ALWAYS_BLOCKED",
    "MAX_MESSAGE_BYTES",
    "MAX_PAYLOAD_BYTES",
    "PROTOCOL_VERSION",
    "AssignmentError",
    "BindingError",
    "EgressPolicyError",
    "EgressVerdict",
    "FirecrackerClient",
    "GuestCapabilityV1",
    "GuestIdentityError",
    "GuestImageV1",
    "GuestMessageType",
    "GuestMessageV1",
    "GuestProtocolSession",
    "GuestSupervisor",
    "HostProbeError",
    "PinnedRuntime",
    "ProtocolError",
    "ProvisionError",
    "ResourceLimitsV1",
    "SandboxAssignmentV1",
    "SandboxHandle",
    "SandboxManager",
    "SandboxState",
    "SequenceError",
    "SupervisorState",
    "TeardownProbeSet",
    "UnknownOperationError",
    "VersionMismatchError",
    "WorkerCapabilities",
    "build_guest_message",
    "build_jailer_argv",
    "build_nftables_ruleset",
    "build_vm_config",
    "check_eligibility",
    "constant_time_equals",
    "frame_message",
    "parse_frame",
    "probe_capabilities",
    "validate_policy",
]
