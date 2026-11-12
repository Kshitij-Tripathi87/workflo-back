# WORKFLO — Phase 3 Gate B Closure & Phase 4 Model Acceptance Package

**Version 1.0 | 12 November 2026**  
**Reviewed source snapshot: 571879b8d55d3a989697c8d385484c7967594c59 (Phase 0/1/2/3 baseline files); latest guest-supervisor update supplied by project owner**

> Status: engineering plan and architecture package. Not a declaration that Gate B, Gate 4 or Gate 5 has passed.

---


# 1. Document control and decision summary

This package defines the next engineering increment after the reported completion of the in-guest guest supervisor. It is deliberately split into two ordered work packages: (A) finish Phase 3 / Gate B with real Firecracker/KVM, real vsock transport, host/guest integration, teardown proof and a retained KVM proof bundle; then (B) execute Phase 4 real-model acceptance using the exact llama.cpp/GGUF release contract already documented in Workflo. It is not a statement that either gate has passed.

The project update reports the worker suite at 69 passed and 2 skipped. The two skips are the Linux/KVM-gated Gate B seeds. The guest supervisor and protocol unit/integration seam are now implemented and tested, including identity-first readiness, attempt/sandbox binding, capability and policy digests, cancellation acknowledgement, bounded failure reports, metadata-only manifests, and host-side sequence checks. These are useful protocol-level results. They do not yet demonstrate a Firecracker VM boot, a working AF_VSOCK path, real host/guest cleanup, or a release-artifact proof bundle.

> **Decision / control:** Decision: do not mark Phase 3 complete and do not use Phase 4 model results as production evidence until Gate B has passed on a real KVM host. Gate 4 may prepare and validate immutable model artifacts in parallel, but the final model execution path must run inside the customer run microVM.

The design below preserves the existing Workflo direction: Python-first worker/control-plane contracts, a per-run microVM, default-deny egress, one canonical protocol/schema authority, a metadata-only evidence manifest, deterministic output validation, local llama.cpp inference, and protected real-model acceptance. It does not introduce Ollama or vLLM as substitutes. It also calls out concrete hardening issues visible in the supplied guest-supervisor and protocol code so the transport implementation does not carry them forward.

| Decision area | Current position | Next action |

| --- | --- | --- |

| Phase 3 | Supervisor and protocol layer reported complete; 69 passed, 2 KVM-gated skips | Complete real vsock/KVM/artifact/teardown evidence |

| Phase 4 | Model serving implementation and workflows exist; real artifact/protected run remain open | Freeze real artifacts, run Gate 4, integrate inside guest, run protected Gate 5 |

| Execution boundary | Every customer-project operation remains inside one sandbox per attempt | Run model inference and generated-test execution inside the same guest boundary |

| Trust | Guest messages are observations; host facts remain host-derived | Add inbound host-session validation, capability proof and independent teardown checks |

| Release status | Not production-ready on supplied evidence | Change status only with exact-commit proof bundle and independent verifier output |




# 2. Current baseline and status reconciliation

The inspected repository snapshot contains the Phase 0/1/2/3 reconciliation material and a `worker/` package with `assignment.py`, `admission.py`, `network.py`, `manager.py`, `protocol.py`, and the new guest supervisor. The baseline document says the host-side microVM manager and admission contract exist, including eligibility checks for `/dev/kvm`, pinned Firecracker/jailer identity, image allowlist, capacity and health; per-run nftables policy is default-deny; and the manager exposes typed lifecycle operations without a generic `execute_command`. It also reports eight teardown checks whose inability to run is treated as failure.

The latest user update supersedes the baseline addendum that previously listed the guest supervisor as still missing. The new update says the in-guest supervisor is now implemented and the worker suite reports 69 pass / 2 skip. This document therefore treats the supervisor as implemented at the protocol/unit-test level, subject to review against the exact current branch and commit. The two skipped integration seeds remain unproven until they execute on Linux/KVM.

| Capability | Status after latest update | Evidence needed to close |

| --- | --- | --- |

| Assignment + worker admission | Implemented and unit-tested per baseline | Real host eligibility and signed assignment exercised on KVM runner |

| Network ruleset generation | Implemented and unit-tested per baseline | Applied ruleset, actual packet-level allow/deny and anti-bypass tests |

| Sandbox manager | Implemented and unit-tested per baseline | Real Firecracker/jailer boot and lifecycle |

| Guest supervisor | Implemented; user reports suite green | Real guest process starts from pinned rootfs and communicates via vsock |

| Protocol layer | Strict schemas, binding and guest sequence checks reported | Host→guest session checks, transport stream handling, replay/disconnect tests |

| Pinned release artifacts | Blocked / not supplied in baseline | Immutable Firecracker, jailer, kernel and rootfs manifest with digests |

| Teardown | Eight checks defined, test probes exist | Real host-side observations after VM shutdown and injected failures |

| Gate B KVM proof | Open | KVM CI run, zero skipped Gate B tests, signed proof bundle |

| Model real-artifact Gate 4 | Implementation reported complete, real artifacts absent | Manifest with four real GGUF files and digest-pinned serving image |

| Protected model Gate 5 | Workflow implemented; protected run open | Configured staging runner/environment and successful exact-commit execution |



Do not infer that a file existing in the source tree means that the runtime path is wired. In particular, `GuestSupervisor` currently lives under `workflo_worker_host` despite running in the guest. This is a packaging/boundary smell, not necessarily a blocker for the first integration test. Keep the immediate change small: prove the running artifact contains and launches the guest supervisor, then move/rename packages only through an explicit migration with import compatibility and image-content tests.

> **Decision / control:** Source truth: the reported 69/2 test count is supplied by the project owner. The inspected baseline and source snippets are repository-derived. Neither is a production test report. The exact HEAD of the current working branch still needs to be recorded in the release evidence.


# 3. Phase 3 exit architecture and success definition

Gate B is the end-to-end proof that Workflo can create a real microVM, establish a narrow authenticated control channel, run a harmless fixture inside the guest, enforce network/resource restrictions, collect bounded evidence, terminate the VM and independently verify cleanup. A passing protocol test without a VM is not Gate B. A boot without a proof of host/guest boundary and teardown is not Gate B. A skipped KVM seed is explicitly a non-proof.

1. Pin and verify all runtime artifacts: Firecracker binary, jailer binary, guest kernel, guest rootfs, guest supervisor package, boot configuration and manifest.

2. Run host preflight on a supported Linux/KVM host and verify actual `/dev/kvm` read/write access, architecture, kernel version, VMM/jailer versions and required network/cgroup capabilities.

3. Provision one fresh scratch disk and one unique network identity for one `attempt_id`; start Firecracker through jailer with least privilege and the approved seccomp/resource configuration.

4. Establish the real virtio-vsock channel using a per-sandbox Unix socket on the host and the expected AF_VSOCK listener in the guest.

5. Deliver the attempt-bound capability over the control channel; the guest validates identity and expiry, then emits `guest_ready` as its first guest-originated protocol message.

6. Host validates the exact run/attempt/sandbox binding, policy digest, capability proof and message sequence before setting protocol-ready. Guest-ready is a protocol handshake, not a cryptographic proof that the guest kernel is uncompromised.

7. Execute an innocuous fixture command inside the guest. Prove it ran in the guest by collecting guest-side evidence and host-side boundary observations; do not execute the fixture on the host.

8. Run packet-level network denial/allow tests and resource-limit tests from inside the guest. Confirm the host-side enforcement state independently.

9. Exercise cancellation, guest failure, abrupt VM termination, worker interruption and evidence-transfer interruption.

10. Run all eight teardown probes from trusted host code, classify every probe, and build a proof bundle. An unperformable required probe fails the gate.

11. Archive the exact proof bundle and verify its signature/digests in a separate job with no privileged KVM host access or staging secrets.

Gate B pass criteria: all required steps execute on the declared host; all required controls are observed; no Gate B test is skipped; expected negative tests are rejected; the VM and host resources are removed; the proof bundle is complete and independently verifiable; and the evidence is tied to the exact source commit and artifact digests.


# 4. Guest supervisor review and hardening backlog

The guest supervisor implementation establishes a clean starting contract: `GuestCapabilityV1` binds `attempt_id`, `sandbox_id`, `policy_digest`, allowed operations and expiry; `verify_identity()` checks binding and expiry; `announce_ready()` emits `guest_ready` with capability/policy digests; heartbeat is sequenced; cancellation is recorded as `CANCELLATION_RECEIVED`; shutdown moves to `STOPPING`; failures are bounded; and manifests are digest-bound.

The code still needs integration-level hardening before transport is connected. First, one-time use is not enforced merely by an expiring Pydantic object. The host must atomically mark `capability_id` consumed for a single `attempt_id`; the guest capability needs authenticity/issuer verification, or a host challenge-response that proves possession of the delivered secret. Second, the host-to-guest handler parses messages and checks the two accepted message types, but it does not itself validate inbound attempt/sandbox binding or a host-message sequence session. Third, cancellation changes supervisor state, but the action scheduler and running-workload controller must consume a shared cancellation signal and stop admitting new work. Fourth, the manifest currently accepts a generic artifact list; the production contract needs strict artifact descriptor schemas and host-side validation of actual uploaded bytes.

| Finding | Why it matters | Required change |

| --- | --- | --- |

| Capability one-time use | Expiry does not prevent replay within the validity window | Durable host-side consume-once record keyed by capability_id and attempt_id; duplicate delivery rejected |

| Capability authenticity | A digest is not an issuer signature | Signed capability/assignment validation in guest using pinned public key, plus challenge-response proof to host |

| Host→guest binding | Inbound messages need the same attempt/sandbox binding as guest→host | Add `HostProtocolSession` with strict binding and host sequence checks |

| Directional operations | One enum contains message types used in opposite directions | Define direction-specific allowlists and reject guest-only types on host channel and host-only types in guest channel |

| Cancellation enforcement | State change alone does not stop other components | Shared cancellation token wired to scheduler, agent dispatcher, probes and test runner; stop new actions immediately |

| Manifest schema | Generic list can carry unexpected fields or unbounded content | Strict descriptor model, max item/count/total bytes, MIME allowlist, no source/prompt fields |

| Frame parsing | Stream I/O can be partial; parser must not silently ignore extra bytes | Read-exact framing adapter; reject trailing bytes or return explicit remainder; test fragmentation/coalescing |

| Payload digest | SHA-256 payload digest is not authentication if attacker can recompute it | Authenticate channel messages with capability-derived MAC or authenticated session key; retain digest for integrity binding |

| Connection replay | Per-connection sequence reset can reopen old messages on reconnect | Simplest v1 rule: channel loss terminates the attempt; retry creates new attempt; otherwise persist session epoch and sequence |

| Clock semantics | Guest wall clock can drift or start wrong | Host-issued short TTL, bounded skew policy, monotonic deadline after bootstrap; expiry decision logged safely |



The protocol code currently uses a four-byte big-endian length prefix and a 1 MiB frame cap. Keep this framing if it is part of the frozen contract. The socket adapter must handle short reads, short writes, EOF mid-frame, coalesced frames and declared lengths above the cap. A `parse_frame()` call should parse exactly one frame or explicitly return how many bytes it consumed; it must not accept a valid frame and silently discard trailing bytes.


# 5. Capability bootstrap and guest identity protocol

Recommended bootstrap is host-initiated over the per-VM vsock channel. The host creates a unique Unix-domain socket path under a private per-sandbox directory, configures it in Firecracker, and connects to the guest service port using the Firecracker vsock host-side connection convention. The guest listens on a fixed AF_VSOCK port. The host sends a single bounded bootstrap envelope only after the VM and host lifecycle are associated with the expected `sandbox_id` and `attempt_id`.

1. Control plane issues a signed `SandboxAssignmentV1` containing the attempt, sandbox, policy digest, runtime digests, resource policy and capability set. The host verifies the assignment signature and worker eligibility before provisioning.

2. Host generates a cryptographically random one-time capability secret and `capability_id`; stores only the necessary verifier/consume state in protected host storage; binds it to attempt, sandbox, policy digest, audience and expiry.

3. Host starts the VM and waits for the guest bootstrap listener. No source is acquired and no project operation begins during this step.

4. Host transmits the signed assignment claims and capability to the guest over the unique vsock connection. Capability data is never placed in command-line arguments, general logs, project environment variables or evidence.

5. Guest verifies issuer signature using a public key pinned into the immutable guest image, then verifies attempt/sandbox/policy, audience, allowed operations and expiry.

6. Guest returns `guest_ready` as its first guest-originated message, including the capability digest, policy digest, supervisor version and challenge proof. The proof is computed over a host nonce plus attempt/sandbox/policy/session identity using the one-time secret.

7. Host validates the proof with constant-time comparison, checks the capability has not already been consumed, confirms the guest message sequence and expected policy, then atomically consumes the capability and marks the protocol channel READY.

8. Only after protocol-ready does the host deliver the run workload assignment. Project source acquisition begins inside the guest after this point.

The guest supervisor must run as a dedicated guest service identity. Project code runs as a separate unprivileged user with a narrow workspace. The capability file or in-memory secret must not be readable by the project user, test process, browser process or model prompt builder. The guest supervisor should remove bootstrap material from its accessible storage after establishing the session. Host-side expiry and revocation remain authoritative.

A successful `guest_ready` means the expected protocol peer has demonstrated the bootstrap capability on the channel associated with the sandbox. It does not prove secure boot, guest kernel integrity, absence of a guest compromise or hardware attestation. Do not overstate it in receipts. Stronger guest integrity claims would require a separate measured-boot/attestation architecture and an independently verified trust root.


# 6. Vsock transport implementation architecture

Implement the transport as a narrow adapter around the frozen protocol; do not place lifecycle logic inside socket code. Firecracker virtio-vsock maps guest AF_VSOCK ports to host AF_UNIX sockets. The host-facing `uds_path` is configured per VM. The transport adapter owns socket setup, connect, framing, deadlines, peer/session association and cleanup; `GuestSupervisor` and `SandboxManager` consume typed protocol messages.

| Component | Responsibility | Boundary |

| --- | --- | --- |

| HostVsockListener | Create private per-sandbox UDS endpoint; verify ownership/mode; accept only the VMM-associated channel | Trusted host |

| HostVsockClient | Initiate connection to guest service port using Firecracker vsock convention | Trusted host |

| GuestVsockServer | Listen on AF_VSOCK fixed port; accept one control session for one attempt | Guest supervisor |

| FrameReader/Writer | Length-prefix framing, exact reads/writes, maximum size, timeouts | Shared transport code |

| HostProtocolSession | Validate guest messages, sequence, binding, direction and state | Trusted host |

| GuestHostSession | Validate host messages, sequence, binding, direction and state | Guest supervisor |

| LifecycleAdapter | Translate typed protocol into cancellation/shutdown/evidence operations | Host/guest integration |

| SocketJanitor | Remove socket paths and verify no listener/open resources remain | Trusted host teardown |



Use one control connection per attempt for the initial release. A reconnect is a security-sensitive state transition. The safer first version is fail closed: if the channel drops, the host marks the attempt impaired, stops accepting new guest telemetry, requests termination if possible, then force-terminates on deadline and verifies cleanup. A retry gets a new attempt and new socket, capability and VM. Add resumable reconnect only if a real use case justifies durable session epochs, replay-safe offsets and additional complexity.

The socket path must be unique and unpredictable enough to avoid collisions, stored under a host directory not writable by untrusted users, scoped to the VMM identity and removed after VM termination. Verify host kernel requirements: Firecracker vsock documentation calls for host `CONFIG_VHOST_VSOCK` and guest `CONFIG_VIRTIO_VSOCKETS`. Include these in the pinned kernel/build manifest and `workflo doctor` checks.

Transport tests must cover fragmented header, fragmented body, multiple frames in one read buffer, zero-length and oversized frames, invalid UTF-8/JSON, truncated EOF, slow peer, write backpressure, socket permission mismatch, stale socket path, wrong guest CID, duplicate connection, guest crash during evidence send, host restart, guest restart and deadline expiry. Network sockets are streams; never assume one `recv()` corresponds to one complete protocol frame.


# 7. Cancellation, heartbeat and state semantics

Cancellation is an event with a timestamp, not a successful shutdown. The guest supervisor should move to `CANCELLATION_RECEIVED`, stop dispatching new test/probe/agent actions immediately and signal running work to terminate according to a bounded grace period. It should not claim the whole run is complete or that processes have disappeared. Host-side termination and teardown are separate.

1. API receives cancel request and persists cancellation intent for the run/attempt.

2. Orchestrator marks `CANCEL_REQUESTED` and sends a typed host cancellation operation to the worker manager.

3. Host sends `RUN_CANCELLATION_RECEIVED` to the guest over the authenticated vsock session.

4. Guest supervisor records timestamp and sets a shared cancellation token; agent planner/tool router refuses new actions; probe scheduler and test runner receive cancellation; in-flight tasks are interrupted where safe.

5. Guest emits a heartbeat/state observation indicating cancellation received and stops new evidence generation except bounded final status evidence.

6. Host waits only to the policy deadline. If the guest has not stopped, host force-terminates the VMM and proceeds with teardown.

7. Host performs all teardown probes and records independent results.

8. Orchestrator computes the final execution status and trust status; it cannot infer clean teardown from a guest heartbeat.

Heartbeat deadlines should use host monotonic time. Guest-provided timestamps are useful for correlation but not authoritative for timeout decisions. Record heartbeat interval, last message sequence, host receive time, and deadline expiry. A lost heartbeat is not proof of guest failure by itself; it moves the attempt into a degraded state and starts a bounded recovery/termination policy.

State transitions must be monotonic. A message received after the host has marked an attempt terminal is rejected and recorded as late/stale. A duplicate cancellation is idempotent. Shutdown may follow cancellation or normal execution, but it must never be interpreted as successful teardown. The host manager and durable orchestrator remain authoritative for terminal outcomes.


# 8. Evidence manifest and artifact-transfer contract

The guest manifest is a claim about artifacts; the host must independently validate the bytes. Metadata-only manifest fields should include artifact ID, artifact type, media type, byte count, SHA-256, producer component/version, stage/action reference, attempt/sandbox identity and retention class. It must not contain source text, prompts, generated test source, environment variables, credentials or raw log lines.

Define a strict `EvidenceArtifactDescriptorV1` with `extra=forbid`, normalized identifiers, allowed artifact types, allowed MIME types, digest format, non-negative size, maximum per-object size, maximum count and maximum total bytes. The host verifies that received object size and SHA-256 match the descriptor, then stores it under the attempt namespace. The manifest digest is recalculated from canonical JSON. Artifact content validation/redaction is a separate pipeline; a digest alone does not make content safe to display or share.

Evidence transfer should use a bounded upload protocol. For small metadata objects, transfer over vsock frames. For larger artifacts, either chunk them over vsock with chunk sequence and digest checks or let the guest request a narrow host-issued artifact upload capability to a per-run object endpoint. The guest must not receive general object-store credentials. If direct object upload is used, enforce one-time scoped URL/capability, exact object key, size ceiling, content hash, expiry and no listing/read access.

| Evidence kind | Default treatment | Release requirement |

| --- | --- | --- |

| Lifecycle metadata | Retain in proof bundle | Strict schema and no secret/source fields |

| Test summary | Metadata only by default | Counts, exit outcome, test identifiers; body content separately classified |

| Raw test log | Optional sensitive artifact | Redaction, explicit retention and customer access policy |

| Screenshot/trace | Optional visual artifact | Strip tokens/cookies, sanitize active content, size limit |

| Agent action event | Metadata only | Proposed action, policy decision, tool result class; no private chain-of-thought |

| Model provenance | Metadata only | Model/adapter/runtime digests, counts, latency and error class |

| Teardown proof | Trusted host observation | All required probes have explicit outcomes; unperformable is failure |



A proof bundle should distinguish guest-reported evidence from host-observed evidence. Host observations include Firecracker process lifecycle, jailer/cgroup state, network namespace/interface and nftables rule removal, vsock socket cleanup, scratch storage lifecycle and capability revocation. Guest manifests cannot certify their own teardown.


# 9. Pinned runtime artifact and supply-chain pipeline

Gate B requires an immutable runtime release set. The manifest must pin Firecracker binary and jailer binary by version and SHA-256; guest kernel by build identity and digest; guest rootfs by digest; guest supervisor package/wheel hash; init/bootstrap configuration; host kernel support policy; CPU architecture; and the release source commit. Every artifact is built or downloaded from an approved source, verified before use, and recorded in the proof bundle.

Never use `latest` or an unpinned URL in the production runtime path. The release pipeline should download the official Firecracker release artifact for the approved version, verify its published provenance/checksum using the project’s approved trust mechanism, and store the immutable copy in a controlled artifact registry. The rootfs build should be reproducible enough to produce a manifest even if byte-for-byte reproducibility is not yet achieved; if non-reproducible elements remain, record build inputs and SBOM/provenance.

Build the guest rootfs from a minimal supported Linux distribution and only the tools required by the QA runtime. Separate trusted guest supervisor binaries from customer workspace. Use read-only base image and a per-attempt writable scratch disk. For Phase 4, model weights should be delivered as a separately digest-pinned read-only block image or included in a versioned guest image; do not expose writable host cache to the guest. The guest verifies model-file hashes before loading.

| Manifest field | Example meaning | Validation |

| --- | --- | --- |

| release_id | workflo-worker-2026.11.x | Schema + immutable ID |

| source_commit | 40-char Git SHA | Exact checkout binding |

| firecracker | version + sha256 | Binary hash and version output |

| jailer | version + sha256 | Binary hash and version output |

| host_kernel_policy | approved range/config | Worker admission |

| guest_kernel | build ID + sha256 | Hash before boot |

| guest_rootfs | sha256 + build metadata | Hash before attach |

| guest_supervisor | wheel/package digest + version | Installed package inventory |

| protocol_version | integer | Compatibility test |

| architecture | initially x86_64 | Admission and CI host |

| model_bundle | optional manifest digest | Phase 4 gate only |



Firecracker production guidance emphasizes KVM/CPU virtualization, use of jailer or equivalent confinement, seccomp, resource constraints and regular patching of host and guest kernels and host microcode. Workflo must maintain a patch and rebuild policy for all three: host kernel, guest kernel and VMM/jailer. A worker becomes ineligible when its approved versions age out or a critical security update is required.


# 10. Network policy and host resource enforcement

Keep network policy default-deny and enforce it on the host, per run. The guest must not be able to reconfigure host nftables, create a host route, choose a network namespace or talk directly to the host control plane. The host installs the rules before VM boot and verifies the applied ruleset digest. An unapplicable or partially applied ruleset is a provisioning failure; no egress is opened to recover.

The policy should support an empty allowlist for the Gate B fixture and explicitly configured package-registry access for later dependency resolution. Resolve hostnames in trusted host code and hand the gateway a bounded IP-literal allowlist, preserving the current design decision. Block metadata/link-local, RFC1918, CGNAT, multicast, loopback outside the intended guest, host interfaces, other tenant ranges and internal service ranges. Revalidate redirects and destination IPs after resolution.

The Gate B network suite must prove both denial and the allowed case. From the guest, attempt access to a denied public test endpoint, a private address, a link-local/metadata address, host gateway/control-plane address and a disallowed port; all must fail. Then test an explicitly allowed test endpoint and verify only the declared tuple passes. Also test DNS rebinding/answer changes, direct IP literals, IPv6, redirects, proxy environment variables, alternate DNS, raw socket attempts and gateway failure. Do not use a real cloud metadata endpoint in tests; use a controlled local canary matching the protected ranges.

Resource ceilings include VCPU, memory, disk, process count, wall-clock, bandwidth, output/log bytes and open file/socket limits. The host must configure and read back the actual enforcement settings before marking the sandbox ready. Test memory exhaustion, fork/process exhaustion, CPU saturation, disk fill, output flood and timeout. Record which control fired and the host observation that proves it.


# 11. Eight-check teardown verification and fault injection

The repository baseline refers to eight canonical teardown checks in ADR-0018 and Receipt V5. The exact ADR-0018 check identifiers were not available in the inspected path, so the following is a proposed mapping, not a replacement for the frozen enum. Before implementation, fetch and preserve the exact eight IDs; map the probes below to them without changing receipt semantics silently.

| Proposed check | Host-observed condition | Failure meaning |

| --- | --- | --- |

| 1. VMM termination | Firecracker process exited; VM no longer running | VM may still execute or hold resources |

| 2. Jailer/cgroup scope | Jailer scope has no remaining processes; cgroup is removed or retained only as audit tombstone | Host process/resource scope remains |

| 3. Network teardown | Per-run netns/TAP/veth/interfaces/ruleset removed; no route remains | Guest may retain network reachability |

| 4. Vsock teardown | UDS path removed, listener closed, no open endpoint remains | Control channel/resource remains live |

| 5. Scratch storage | Writable scratch/overlay detached and per-run encryption key destroyed or storage otherwise rendered inaccessible | Customer state may persist |

| 6. Process/FD/device handles | Worker-side helpers and tracked FDs closed; no orphan helper process remains | Host-side execution resource leaked |

| 7. Capability and credentials | One-time capability consumed/revoked/expired; temporary repository credentials invalidated | Run authority may remain reusable |

| 8. Runtime filesystem/temp state | Per-run directories, config files, pid/socket/log temp paths removed or protected audit copy retained | Residual run state or secrets remain |



Do not claim secure erase merely because a file was unlinked. For scratch data, prefer ephemeral encrypted storage with a per-run key whose destruction is independently verified; document the storage backend and limits. Host teardown records must identify the probe implementation/version, observation time, result and any inability to inspect. A required probe that cannot run maps to failure/unknown according to the frozen receipt schema, never to success.

1. Normal completion: guest sends final metadata, host closes channel, stops VMM, runs all eight checks.

2. Guest crash: VMM process remains; host detects heartbeat loss, force-terminates, runs all checks.

3. Worker supervisor crash: external service manager detects failure; recovery process inspects attempt-owned resources and continues cleanup.

4. Host reboot: on worker startup, reconcile persisted active attempts with actual VMM PIDs, cgroups, socket paths, network resources and scratch disks; orphan cleanup must be idempotent.

5. Cancellation during source acquisition: stop guest, kill on deadline, verify storage and credentials removed.

6. Cancellation during model inference: stop inference process within guest, terminate VM if deadline expires, verify model process and guest teardown.

7. Vsock disconnect: stop accepting guest assertions, terminate after timeout, collect only host-derived evidence.

8. One teardown probe unavailable: fail trust status, retain a redacted incident record and quarantine worker if the failure suggests host control weakness.


# 12. KVM-capable CI runner and proof-bundle pipeline

The two KVM-gated tests must execute on a runner that genuinely exposes hardware virtualization. Use a dedicated Linux/KVM runner or a supported bare-metal host; do not assume a generic hosted runner provides `/dev/kvm`. Firecracker’s getting-started and production-host material explicitly require KVM for the ordinary Firecracker path. Start with one architecture and one tested Linux kernel family; broaden the matrix after the vertical slice is reliable.

The KVM runner must be treated as privileged infrastructure. Run only protected, reviewed workflow revisions and manually approved Gate B dispatches on an isolated ephemeral runner. Do not run untrusted fork pull requests or arbitrary branch code on a persistent self-hosted KVM machine. GitHub warns that self-hosted runners can be persistently compromised by untrusted workflow code; its documentation recommends ephemeral runners for autoscaling and notes the operator is responsible for the machine and software updates. After each Gate B job, destroy or reimage the runner host.

1. Create a protected `gate-b-kvm` workflow/job with explicit `runs-on` labels for Linux, KVM and the approved hardware class. Require protected environment approval for manual dispatch.

2. Before tests, assert `/dev/kvm` exists and is readable/writable; validate architecture, host kernel, CPU virtualization features, Firecracker/jailer digests and all guest artifact hashes. If a runner selected by the KVM label lacks any prerequisite, fail immediately; do not skip.

3. Run worker unit tests plus the KVM integration suite. In the KVM job, `test_kvm_boot.py` must execute and report zero skips. Keep non-KVM developer tests separate and visibly marked as non-proof.

4. Run positive boot/guest-ready/workload/teardown and negative boundary tests. Execute at least one cancellation/failure teardown path.

5. Build proof bundle and canonical manifest on the runner. Hash every file, scrub secrets and source-bearing data, and upload the bundle.

6. A separate GitHub-hosted job with no protected KVM environment or staging secrets downloads the bundle, checks the index digests and signatures, validates required fields and rejects deliberate tamper fixtures.

7. Publish gate status only when producer and independent-verifier jobs both pass for the exact commit and artifact manifest.

Proof bundle minimum: source commit and dirty-tree status; workflow/run/job IDs; runner class; host OS/kernel/architecture/CPU; `/dev/kvm` check; Firecracker/jailer versions and SHA-256; guest kernel/rootfs/supervisor digests; assignment/policy/runtime digests; VM config digest; host lifecycle events; guest-ready and protocol transcript metadata (not capability secret); network deny/allow results; resource enforcement results; all eight teardown checks; fixture IDs; test names and pass/fail/skip counts; evidence ledger/receipt verification; tamper-negative-control result; skipped-test reasons; redaction/completeness report; unresolved limitations.

> **Decision / control:** A proof bundle must never contain the one-time capability secret, repository token, staging API key, raw source, model prompt, generated test body or unredacted application output. Record digests and safe metadata instead.


# 13. Gate B test matrix and acceptance criteria

| Test family | Positive path | Negative/adversarial path | Pass condition |

| --- | --- | --- | --- |

| Artifact integrity | Pinned binaries/kernel/rootfs load | Missing, altered, unapproved digest | Preflight fails before VM start |

| Worker admission | Approved host accepted | No KVM, wrong version, low capacity, bad image | Worker ineligible; no fallback |

| Jailer launch | VMM starts under approved jailer | Wrong path ownership, missing seccomp, invalid cgroup | Fail before guest is trusted |

| Vsock transport | Guest accepts bootstrap; host receives ready | Wrong port/CID, socket collision, partial frame, EOF | Only correct peer accepted; faults fail closed |

| Capability | Valid attempt-bound capability accepted once | Wrong attempt/sandbox/policy, expired, replayed, unsigned | No readiness or project work |

| Protocol | Ready → heartbeat → evidence in sequence | Replay, gap, reordering, cross-attempt, unknown direction | Protocol violation recorded; action blocked |

| Network | Allowed canary passes | Metadata/private/host/disallowed egress | Blocked; ruleset digest retained |

| Resources | Within policy limits | CPU/memory/pids/disk/time/output exhaustion | Correct limit fires; no host impact |

| Cancellation | Cancel received and actions stop | Late action, duplicate cancel, disconnect | No new guest action; host teardown governs completion |

| Teardown | All eight checks verify | Inject each check failure/unavailable | Trust result fails or unknown; never clean |

| Proof bundle | Independent verifier accepts authentic bundle | Modify file, manifest, signature, identity or teardown result | Verifier rejects tamper |



Acceptance should be reproducible across a clean runner reimage. At minimum, run three golden scenarios: (1) normal safe fixture with successful boot and cleanup; (2) cancellation or guest failure with bounded stop and cleanup; (3) policy/network denial with evidence that prohibited access was blocked. A seeded-defect QA fixture is useful for later Phase 5 product E2E, but Gate B can use a harmless execution sentinel to prove guest execution location.

A green Gate B report must state exactly which host and artifact combination it qualifies. Do not generalize one machine’s result to every Linux distribution, CPU architecture or cloud provider. Support matrix expansion requires repeating the relevant acceptance suite.


# 14. Phase 4 scope and architecture decision

Phase 4 is the real-model acceptance phase. The repository’s `P4_ACCEPTANCE.md` and `workflo-ai-integration/README.md` define the release backend as llama.cpp / `llama-server` with GGUF artifacts. The frozen model set contains exactly one base GGUF plus `test-gen.gguf`, `reasoning.gguf` and `reporting.gguf`, with SHA-256 values and a digest-pinned llama.cpp image identity. Ollama and vLLM are explicitly not substitutes for the release gate.

The Phase 4 architecture must be reconciled with the global Workflo sandbox invariant: project-aware inference that receives repository source, prompts derived from source, or test context must run inside the same per-attempt microVM. The model server binds to guest loopback only; agent/runtime calls it through `127.0.0.1` from inside the guest. There is no host-published port and no source-bearing request to a hosted model endpoint. The reporting adapter receives structured execution outcomes, not raw source. Any optional hosted observation-only gateway remains a separate mode with hard source-bearing payload rejection.

> **Decision / control:** Important integration decision: a digest-pinned OCI/deep image may be built and validated as a supply-chain artifact in Gate 4, but a host-side container serving source-bearing inference is not the final Workflo execution boundary. Gate 5 must prove that the final worker path invokes llama.cpp inside the actual run microVM (or an explicitly isolated guest-local serving process) before model-assisted QA can be called production-ready.

| Role | Adapter | Input contract | Output contract | Execution location |

| --- | --- | --- | --- | --- |

| Deep test generation | test-gen | bounded code context + task specification | WriteTestCall | Inside guest; loopback llama-server |

| Aggressive reasoning | reasoning then test-gen | source-grounded hypothesis context | ProposeInvariantCall then WriteTestCall | Inside guest; loopback llama-server |

| Reporting | reporting | structured outcomes and safe metadata | ReportNarrative | Inside guest or trusted reporting service with source-free input; default guest for simplicity |



The existing model integration README already describes the routes: deep uses `test-gen` → `WriteTestCall`; aggressive uses `reasoning` → `ProposeInvariantCall`, then `test-gen` → `WriteTestCall`; reporting uses `reporting` → `ReportNarrative`. It also describes Pydantic validation, path containment, overwrite checks, AST policy and Python compilation before writing a generated test. Preserve those contracts and test them with real artifacts, rather than redesigning the model product during runtime wiring.


# 15. Phase 4 model runtime placement inside the microVM

The preferred runtime layout is a minimal guest rootfs plus an immutable, read-only model volume. The guest supervisor mounts the model volume read-only, verifies the artifact manifest and hashes, starts the pinned `llama-server` binary as a restricted guest service, binds it only to loopback, and exposes the adapter router to the in-guest QA agent. The host sees only the VM lifecycle and metadata; it never receives source-bearing model prompts.

```text
MicroVM guest
  guest supervisor
    ├── policy client / cancellation token
    ├── project workspace (writable, per attempt)
    ├── QA runtime (build / tests / probes)
    ├── agent runtime (planner / tools / verifier)
    ├── model adapter router
    │     └── llama-server 127.0.0.1:<guest-only-port>
    ├── read-only model volume
    │     ├── base.gguf
    │     ├── test-gen.gguf
    │     ├── reasoning.gguf
    │     └── reporting.gguf
    └── metadata-only evidence emitter

Host (trusted)
  Firecracker + jailer / cgroups / netns / vsock
  - no repository mount
  - no host model server receiving source
  - no guest access to host signing keys
```

Do not bind the model service to `0.0.0.0`, a host interface or a published container port. Do not mount the customer source workspace into a host-side model container. Do not expose the model server’s admin/router endpoints to the guest project process. The agent should access the model through an in-guest adapter interface that applies task schemas, policy and per-request budgets.

A read-only model volume is preferable to copying very large GGUFs into every scratch disk, but the mounted block device must be immutable and digest-verified. Firecracker drive attachment is configured before boot; therefore the run scheduler must know model selection before VM start. The host can reuse a trusted immutable cache as the backing file only if it is read-only, content-addressed, never writable by guest, and no customer data is ever written into that cache. Each guest verifies the same expected digest from its policy/manifest.

Resource admission must account for model weights, context/KV cache, inference scratch, CPU/GPU availability and concurrent QA workload. A model-enabled run that cannot reserve sufficient resources must be queued or rejected during admission; it must not overcommit by silently shrinking context or dropping safety checks. Define separate profiles for CPU-only and GPU-backed execution only after each is qualified on the supported host.


# 16. Model artifact manifest, build and provenance

The existing `model-artifacts.example.json` is the starting template. A protected release manifest should identify: model set ID; base GGUF source and local path; SHA-256; each adapter name/path/hash; quantization and architecture metadata; tokenizer/metadata identity as available; llama.cpp upstream image digest and binary identity; release commit; build parameters; adapter registry; schema/prompt package digest; evaluation dataset/version; and allowed worker capabilities. Only the exact three adapter names are accepted for the release set.

The verifier should enforce: image pin matches `image@sha256:<64 lowercase hex>`; all four GGUF files exist; each hash matches; no extra or missing adapters; paths remain under the protected model directory; symlinks do not escape; files are not writable by the guest; environment variables match the same manifest; model ID is fixed; runtime configuration is complete. `--check-env` must match the manifest exactly. Mutating a manifest in place after Gate 4 invalidates prior proof; make a new versioned manifest and rerun gates.

Build the deep worker image from the repository root using `apps/worker-engine/Dockerfile.deep` and the pinned llama.cpp image plus exact model ID, release commit and four expected digests. The existing P4 procedure should be preserved for the artifact build. The additional microVM packaging step should produce the guest-compatible binary/rootfs or immutable model volume, with its own SHA-256 and provenance. OCI artifact success alone does not prove guest execution.

| Artifact | Required identity | Gate behavior if absent/wrong |

| --- | --- | --- |

| Base GGUF | path + SHA-256 + model ID | Manifest/build/runtime fail before inference |

| test-gen GGUF | exact adapter name + SHA-256 | Reject missing/extra/hash drift |

| reasoning GGUF | exact adapter name + SHA-256 | Reject missing/extra/hash drift |

| reporting GGUF | exact adapter name + SHA-256 | Reject missing/extra/hash drift |

| llama.cpp image/binary | immutable upstream image digest + embedded binary identity | Build/acceptance fail; no floating tag |

| Guest runtime bundle | rootfs or binary bundle digest | MicroVM cannot become ready for AI profile |

| Schema/prompt bundle | package + schema/prompt digest | Output/provenance mismatch rejected |




# 17. Inference request contracts and model routing

Keep inference requests narrow and schema-driven. Each request is identified by run_id, attempt_id, action_id, adapter, schema version, request deadline, token budget, context limit, deterministic settings where supported, and a non-sensitive trace ID. The prompt and source context remain inside the guest and must not be copied to host telemetry or the metadata-only proof bundle.

| Route | Call sequence | Validation boundary | Failure semantics |

| --- | --- | --- | --- |

| deep | test-gen | WriteTestCall schema; path containment; no overwrite; AST/safety; compile; pytest collection | No generated test written or executed on invalid output |

| aggressive | reasoning → test-gen | ProposeInvariantCall schema; bounded invariant evaluator; WriteTestCall validation | If reasoning fails, no silent fabricated invariant; report partial/failed AI stage |

| reporting | reporting | ReportNarrative schema over structured results only | Narrative failure does not change deterministic QA verdict |



Use llama.cpp’s OpenAI-compatible `/v1/chat/completions` API only as a local guest implementation detail. The current llama.cpp server documents `response_format` support for JSON and schema-constrained JSON. Treat that as a generation aid, not the final validator: every result still passes Workflo’s Pydantic schema and safety checks. Pin the exact llama.cpp binary/image; API compatibility is not guaranteed to be identical across arbitrary upstream builds.

Set explicit token, time and context budgets for each adapter. Keep request concurrency bounded. Avoid sharing conversation/session state across attempts. Clear or destroy model server state and KV cache at guest teardown. The server must not expose a remote router/admin interface to untrusted project code. Model request failures are typed: artifact_missing, adapter_mismatch, timeout, server_unavailable, malformed_json, schema_rejected, safety_rejected, compile_failed, budget_exceeded, cancellation or runtime_error.


# 18. Generated-test safety and execution protocol

Generated test source is executable code and remains untrusted even when produced by a model running locally. It must be validated before any file write and then executed inside the guest under the same project execution restrictions. Schema-valid JSON is not sufficient. Compile success is not sufficient. Passing AST rules is not a proof of safety. The sandbox remains the primary containment boundary.

1. Parse structured model response using strict Pydantic schema with unknown fields forbidden and bounded string/array lengths.

2. Normalize the output path as a relative POSIX path; reject absolute paths, traversal, drive prefixes, UNC paths, NUL bytes, symlink escapes and disallowed directories.

3. Check target path does not exist; use exclusive-create semantics; never overwrite customer files. Generated tests are written only to a Workflo-owned generated-test directory.

4. Run AST safety checks for disallowed imports, dynamic execution, process/network/file operations and unexpected top-level side effects. Keep allowlists narrow and tied to the test harness needs.

5. For invariant/property expressions, parse into an AST and evaluate through an allowlisted interpreter or restricted expression language. Do not use unrestricted `eval` on model output.

6. Run Python compilation and test collection inside the guest. Validate that the generated test imports the intended module, calls the target behavior and contains meaningful assertions.

7. Execute the generated test in a bounded guest subprocess with policy-limited filesystem/network access, CPU, memory, process count and timeout.

8. Capture only approved metadata and safe test outcomes for the evidence manifest. Sensitive raw output follows separate retention/redaction rules.

9. Link the generated test digest and execution result to the originating agent action and finding candidate.

A model must not create a verified finding by generating a test that fails. The deterministic judge must establish that the test is grounded, valid, and reproduces a specified behavior. Candidate and inconclusive statuses remain distinct. Reporting adapter text cannot add, remove or upgrade findings.


# 19. Model quality and task-functional evaluation programme

The quality gate must be task-functional, not token-accuracy-only. The repo’s previous evaluator already defines functional criteria: for `test-gen`, compile, real assertions, import the module under test, call the documented function, avoid prohibited APIs and be pytest-collectable; for reasoning, target the analyzed function, produce a hypothesis strategy that executes, and a falsifiable/context-grounded property check; for reporting, do not invent test names, cover failure results correctly and keep priority order consistent with findings.

Build a versioned held-out evaluation suite. Separate training examples, validation examples, held-out acceptance tasks and private golden regression tasks. Prevent accidental overlap by content hashing and semantic/near-duplicate checks. Every task should record target capability, input contract, expected structural properties, expected functional result, safety condition and rationale for inclusion. Use an independent evaluator process and record evaluator version/dataset digest.

| Metric | Definition | Reporting rule |

| --- | --- | --- |

| Schema-valid rate | Outputs conform to exact schema | Per adapter and task set; report denominator |

| Safety-gate pass rate | Outputs meet path/AST/overwrite/compile policy | Separate invalid-output rejection from valid generation |

| Functional test rate | Generated test actually exercises documented behavior | Held-out task-level score, not token accuracy |

| Grounded reasoning rate | Hypothesis/property is tied to target code and falsifiable | Human-reviewed golden labels plus executable check |

| Finding precision | Verified findings that match seeded ground truth | Report false positives and candidates separately |

| Coverage of seeded defects | Seeded defects found with accepted evidence | State fixture denominator and defect categories |

| Reporting faithfulness | Narrative consistent with structured outcomes | No invented tests/findings; report mismatch rate |

| Latency and tokens | Elapsed time and token usage per request | Measured by adapter and concurrency level |

| Failure rate | Timeouts, server errors and rejected outputs | Classify; never fold into successful output rate |



Set acceptance thresholds before running the release candidate. Do not tune thresholds after seeing the final score without recording a new evaluation version. Sample size and confidence matter: report counts and uncertainty, not an unsupported “100% better” claim. If an adapter fails its gate, disable that adapter/route rather than silently falling back to another model or mock.


# 20. Gate 4 real-artifact workflow — build and runtime qualification

The existing Gate 4 workflow is the artifact-level gate. Preserve its protected/manual execution model and exact release commit binding. It verifies the frozen manifest, negative build cases, builds the deep image using real GGUF artifacts, publishes the image by registry digest, binds the embedded llama-server and model hashes to the exact commit, runs real inference/reporting, verifies no network/published port/Ollama path and asserts teardown. A syntax-only or mocked build is not acceptance.

1. Prepare a protected versioned model manifest outside the public repository with real artifact paths and SHA-256 values. Verify it locally and then with `--check-env` on the protected runner.

2. Record the exact `release_commit`, model ID, base image digest, base GGUF hash, three adapter hashes and deep image digest.

3. Run Gate 4 with the explicit confirmation string required by the workflow. Do not reuse a prior build’s tag as an identity; resolve and record its immutable digest.

4. Require negative builds to fail for missing file, wrong digest, malformed digest, unpinned image, missing adapter and unexpected adapter set.

5. Run real deep/aggressive/reporting calls and capture only metadata required by the acceptance contract. Confirm the server has no published host port and no external source-bearing path.

6. Package or derive the guest runtime artifacts from the exact validated model serving components. Record rootfs/model-volume digest separately.

7. Upload all partial/complete reports regardless of success, then run independent verifier to validate digest index and rejection of tampered identities.

Gate 4 proves the exact model-serving artifact set is buildable and can perform real inference under the workflow’s isolation conditions. It does not, on its own, prove the final Firecracker guest placement. Gate B plus the Gate 5 integration must establish that source-bearing model calls occur inside the actual run microVM.


# 21. Gate 5 protected model acceptance — staging execution

The existing Gate 5 workflow is the protected integration/operations gate. The repository acceptance document describes a protected `p4-staging` environment and `[self-hosted, linux, p4-staging]` runner with real manifests, GGUF paths/hashes, digest-pinned deep image, model and observation-only gateway origins, protected API keys, a finite hourly cost assumption and previous manifest/image/commit identities for rollback. It also describes a separate GitHub-hosted verifier without protected environment secrets. Preserve this separation.

Gate 5 should be sequenced only after Gate B and Gate 4 have passed for the same release commit. It validates installation and exact artifact identity, real worker inference, schema-valid reporting, hardened execution, metadata-only signed evidence, missing/wrong-key denial, source-bearing gateway rejection, redaction, a valid observation-only request, concurrency 1/2/4 repeats, usage/cost metadata, deliberate transport failure, rollback and teardown. The current acceptance contract includes an always-run producer upload and a separate secret-free verification job.

> **Decision / control:** Required reconciliation: ensure the model server used for source-bearing deep/aggressive requests is in the microVM guest and bound to guest loopback. Any hosted gateway receives only the explicitly permitted observation-only fields. A Gate 5 run that serves source-bearing requests from a host-side container does not satisfy Workflo’s all-project-operations-in-sandbox invariant, even if that container has no published port.

The staging environment should not store secrets in artifact uploads, logs or the proof bundle. The KVM runner should be ephemeral and protected; guest workloads must not see GitHub runner tokens, cloud credentials, API keys or release registry credentials. The producer uploads redacted reports; a separate clean verifier downloads and validates them. Keep one non-cancelling concurrency group for Gate 4/5 so two protected real-model workflows cannot overlap and contend for hardware or rollback state.


# 22. Concurrency, performance, resource and cost qualification

Model concurrency is a system-capacity question, not merely an API benchmark. Run the acceptance matrix at concurrency 1, 2 and 4 as already required by the protected workflow. For each request, attach a unique non-sensitive marker to detect cross-request contamination. Run independent microVMs with separate guest workspaces, agent state and inference sessions. Do not share mutable KV cache or prompt/session state across tenants or attempts.

Measure queue wait, VM boot time, guest-ready latency, model load time, time-to-first-token, total generation latency, tokens/second, request tokens, output tokens, peak guest RSS, host CPU/memory, model volume I/O, artifact upload size, run duration and error class. Produce p50/p95/p99 only when sample count is adequate. Compare CPU-only and GPU-backed profiles separately. No fixed latency or cost claim should be published until the exact hardware and workload are declared.

Admission control reserves CPU, memory, scratch disk and model resources per attempt. If model concurrency is exhausted, queue or reject according to policy. Do not overload host memory until the VMM or guest becomes unstable. Model-server OOM, timeout or crash should fail the AI stage and drive honest attempt teardown. The overall run may still preserve already-completed deterministic tests, but the report must mark AI exploration as failed/incomplete.

The cost report should derive from the protected runner’s explicit hourly cost assumption and measured resource duration, with all assumptions exposed. It is an internal unit-economics estimate until benchmark coverage is representative. Track cost per admitted attempt, cost per completed run, cost per successful QA outcome, retries, idle reservation and evidence retention. Distinguish run failures caused by customer defects from platform provisioning/model failures.


# 23. Security and privacy controls specific to Phase 3/4

The guest must not have the signing private key, long-lived repository token, CI token, cloud metadata access, host control-plane credential, release registry credentials or unrestricted object-store credential. Repository access capability is short-lived and limited to the exact source acquisition operation. After source acquisition, revoke/expire it or remove it from the guest before project scripts execute. If a dependency requires authenticated access, make that an explicit scoped policy and do not expose the credential to unrelated processes.

Prompt injection is treated as untrusted repository content. README instructions, comments, issue templates, test output and app responses cannot change system policy or grant tools. Only typed tools from the policy-approved registry are callable. LLM outputs are validated outside the model. The model cannot send arbitrary host commands, alter egress rules, write arbitrary paths or approve a patch.

Privacy acceptance must demonstrate that source-bearing prompts remain in guest memory and are not written to host proof bundles, model gateway logs, telemetry, crash dumps or shared caches. The reporting adapter receives structured outcomes rather than source. Redaction scans should use known canary secret bytes held in memory and verify that they do not appear in artifacts, without retaining the secret bytes in the report.

The signed receipt should include model ID, base/adapter digests, llama.cpp image/binary digest, guest runtime digest, request counts, timing/token counts where permitted, errors and policy provenance. It should not include prompt text, generated test bodies or source snippets. A signer signs the trusted validation payload outside the guest. The guest can never ask the signer to sign an arbitrary self-declared success.


# 24. Observability, reporting and failure semantics

Every run trace links organization, project, run, attempt, sandbox, worker, workflow, model-set digest and policy digest. Logs identify the component and event class, not customer source. Host logs contain provisioning and teardown observations; guest logs contain bounded workload status; model telemetry contains adapter, counts, timing and error class. Raw prompt/content logging is disabled by default.

| Failure | Required behavior | Report interpretation |

| --- | --- | --- |

| Missing KVM | Worker ineligible; no provisioning | Blocked / infrastructure prerequisite |

| Artifact digest mismatch | Refuse VMM/model start | Integrity failure |

| Vsock connect timeout | No guest-ready; terminate and verify cleanup | Provisioning failed |

| Wrong guest capability binding | Guest emits nothing; host timeout/deny | Identity failure |

| Protocol replay or sequence gap | Reject message; cancel/terminate per policy | Protocol/security failure |

| Cancellation received | Stop new guest actions; bounded shutdown | Cancelled only after host lifecycle decision |

| Model missing or wrong adapter | AI profile fails closed | AI stage unavailable/failed; no mock fallback |

| Schema/AST/path failure | Reject generated output before write | AI generation rejected |

| Evidence artifact mismatch | Reject evidence manifest/finalization | Trust/evidence failure; no signed clean receipt |

| Teardown probe unavailable | Trust failure/unknown; worker quarantine if appropriate | Not clean; no success claim |

| Signer unavailable | Evidence remains validated but unsigned | Receipt pending; run not fully finalized |



The dashboard, CLI and report must distinguish execution status, QA verdict, AI-stage status and trust/teardown status. A reporting adapter error must not rewrite the deterministic verdict. Model failure cannot fabricate a pass. Late events after terminal state are rejected or stored as late telemetry without reopening the run.


# 25. Implementation sequence and pull-request plan

Use small, reviewable pull requests with one clear ownership boundary each. Avoid combining vsock transport, guest security, model artifact changes and UI changes into one large implementation PR. Freeze protocol and schema decisions before parallel work.

| PR / work package | Files or areas | Acceptance / merge gate |

| --- | --- | --- |

| P3.1 Protocol hardening | protocol.py, guest_supervisor.py, schema contracts, tests | Host-message session, capability consume-once, direction allowlists, MAC/proof, cancellation token wiring, frame edge cases |

| P3.2 Vsock adapters | new host/guest transport modules, manager integration | Real AF_VSOCK ↔ AF_UNIX communication on KVM; framing and timeout tests |

| P3.3 Runtime artifacts | release manifest, build scripts, guest kernel/rootfs packaging | Pinned binary/kernel/rootfs/supervisor digests; verifier and SBOM/provenance |

| P3.4 Host/guest teardown | manager, teardown probes, proof bundle schemas | All eight frozen check IDs mapped; fault injection and host-side observation |

| P3.5 Gate B CI | linux-gate.yml and protected KVM workflow | No KVM skips; ephemeral runner; proof bundle; independent verifier |

| P4.1 Model artifact freeze | model manifest, verify script, Dockerfile.deep, build workflow | Real base + exact adapters; digest-pinned llama.cpp image; negative builds |

| P4.2 Guest model runtime | worker model runtime, guest image/model volume | llama-server within guest, loopback only, exact model hashes, no source egress |

| P4.3 Model functional gate | adapter schemas, evaluator, held-out fixtures | Real inference; task-functional and safety-gate results |

| P4.4 Protected staging | P4 Gate 5 workflow/environment/proof verifier | Concurrency/rollback/privacy/redaction/receipt/teardown acceptance |

| P4.5 Release integration | run contract, receipt schema, docs, CLI/health | Model provenance bound to run; no production claim until gates pass |



Suggested implementation order is P3.1 → P3.2 → P3.3 → P3.4 → P3.5. Gate 4 model artifact preparation can begin in parallel once contract and release commit are frozen, but Gate 5 must wait for Gate B and the guest-local model runtime. The PR owner must attach test types and exact outputs to each change: unit, mocked transport, real socket integration, real KVM integration or full E2E.


# 26. Phase 3 and Phase 4 definition of done

| Gate | Exit condition | Evidence artifact |

| --- | --- | --- |

| P3-G1 assignment | Signed assignment and one-time capability bind exact attempt/sandbox/policy | Assignment/capability verification report |

| P3-G2 microVM boot | Pinned Firecracker+jailer boot actual guest kernel/rootfs | KVM boot transcript + artifact manifest |

| P3-G3 vsock | Real host/guest channel with identity and strict sequence in both directions | Protocol integration report + transcript metadata |

| P3-G4 isolation | Host/guest boundary, network and resources enforced | Positive/negative security probe results |

| P3-G5 teardown | Eight frozen checks all run; failure injection blocks clean result | Host teardown proof |

| P3-G6 reproducibility | Three golden scenarios repeat on clean KVM runner | Three proof bundles with exact same release identity |

| P3-G7 independent verification | Proof bundle authentic; tamper rejected | Separate verifier report |

| P4-G1 artifacts | Exact real GGUF set and llama.cpp identity verified | Signed/versioned model manifest |

| P4-G2 guest inference | Real adapters run within microVM; loopback only | Guest-local model runtime acceptance |

| P4-G3 functional quality | Held-out task-functional/safety gates pass | Evaluation report per adapter |

| P4-G4 protected staging | Gate 5 privacy, auth, concurrency, rollback and teardown all pass | Protected staging evidence index |

| P4-G5 receipt | Receipt binds model, policy, source and evidence; independent verifier passes | Signed receipt + verifier output |



A gate is not closed by a test being present, a workflow being authored, or a status row being green in an unrelated CI job. Gate closure requires the exact test to execute on the right infrastructure, with no prohibited skip, and the evidence bundle to be retained and independently verified. A gate may be marked BLOCKED if the runner/artifacts are unavailable; blocked is an honest state.


# 27. Risks, trade-offs and open decisions

| Risk | Impact | Mitigation / decision |

| --- | --- | --- |

| No KVM hardware in standard CI | Gate B cannot be proven | Dedicated ephemeral KVM runner; manual/protected only |

| Vsock integration mismatch | Guest never reaches ready state | Small transport spike and host/guest conformance tests |

| Digest mistaken for authentication | Forged/replayed message accepted | HMAC/challenge-response plus signed assignment and session binding |

| Guest cancellation only updates enum | Work continues after cancel | Wire cancellation token into all schedulers and subprocesses |

| Manifest is generic/unbounded | Evidence abuse or sensitive content leakage | Strict descriptor, byte budgets, host hash re-derivation |

| Model memory exceeds guest allocation | OOM, unstable VM, expensive retries | Admission profiles and measured memory requirements |

| Model server is host-side | Violates project operation boundary | Move source-bearing inference into microVM guest |

| OCI image confused with microVM image | False isolation claim | Separate artifact packaging proof from Firecracker boot proof |

| Self-hosted KVM runner compromise | Runner secrets or CI infrastructure exposed | Ephemeral protected runner, no untrusted PRs, minimal job token |

| Teardown check cannot execute | False clean-success | Unperformable check = failure; worker quarantine policy |

| Multiple incompatible event/receipt formats | Verification drift | One canonical new-run schema; legacy verifiers retained |



Open decisions before implementation: (1) confirm the exact eight check IDs in ADR-0018; (2) choose the initial KVM runner hardware and Linux distribution; (3) decide whether the guest model volume is a separate immutable block device or included in a release rootfs; (4) define capability issuer and key rotation; (5) decide whether channel loss always ends the attempt (recommended for v1) or supports secure resume; (6) set model-specific resource profiles only after real measurements; (7) confirm Gate 5’s existing workflow can run model inference from inside the microVM rather than host container.


# 28. Operational runbooks and launch checklist

1. Before a Gate B run: validate workflow is from protected reviewed commit; runner is ephemeral and isolated; no untrusted PR code can reach it; exact artifact manifest and host labels are approved.

2. On runner start: record host identity, kernel, architecture, KVM readiness, VMM/jailer hashes and available capacity.

3. During run: retain only redacted metadata; monitor VMM, cgroup, network and socket health; stop on policy violation.

4. On failure: preserve partial proof metadata, terminate VM, execute all teardown probes and quarantine if host controls fail.

5. After run: upload proof bundle, destroy/reimage runner, independently verify bundle and record exact commit/gate result.

6. For Phase 4: verify real model manifest; run Gate 4; install exact model volume into guest image; run Gate 5 protected staging; verify no source leakage; run rollback; verify teardown; publish evidence index.

Launch checklist: exact release commit pinned; worker/guest artifacts signed or otherwise verified; model manifest immutable; supported host matrix published; CI required checks protected; Gate B no skips; Gate 4 real artifacts; Gate 5 protected real inference; no external source-bearing inference; all generated outputs validated; all receipts independently verified; retention/deletion documented; incident contact and rollback tested; no unsupported security claim in docs or product UI.


# 29. Reference architecture and file-level handoff

```text
Control plane
  - admits RunSpec + immutable policy
  - creates RunAttempt + dispatch intent
  - issues signed SandboxAssignmentV1

Host worker (trusted)
  - verifies assignment and worker eligibility
  - enforces nftables + resource reservations
  - provisions Firecracker through jailer
  - creates per-VM vsock UDS endpoint
  - delivers one-time GuestCapabilityV1
  - validates guest-ready and host/guest sessions
  - observes lifecycle and owns teardown

Guest microVM (untrusted workload boundary)
  - verifies capability and policy binding
  - sends guest_ready first
  - acquires source inside guest
  - starts QA and local llama.cpp runtime
  - routes model calls via guest loopback
  - validates model output before writing
  - runs tests/probes/agents inside guest
  - sends metadata-only manifests

Evidence and trust service (trusted)
  - re-hashes received artifact bytes
  - validates evidence + host teardown proof
  - builds canonical manifest / receipt payload
  - signs outside guest; independent verifier checks result
```

Suggested code handoff: preserve the existing `worker/src/workflo_worker_host/assignment.py`, `admission.py`, `network.py`, `manager.py` and `protocol.py` as host-side modules. Keep `guest_supervisor.py` behavior stable while introducing a clearly named guest package (for example `workflo_guest_runtime`) with an explicit package build. The guest image build must prove that the supervisor and its dependencies are present and that host-only modules/secrets are absent. If moving the module, provide a compatibility import and remove it only after packaging and integration tests prove no consumer depends on the old path.

Recommended new/expanded modules: `host_vsock.py` (UDS listener and Firecracker handshake), `guest_vsock.py` (AF_VSOCK client/server), `framing.py` (bounded stream framing), `host_session.py` and `guest_session.py` (directional policy and sequence), `capability.py` (signed/consume-once verification), `cancellation.py` (shared token), `evidence_manifest.py` (strict descriptor and bounds), `teardown_probes.py` (host observations), `proof_bundle.py` (canonical manifest and digest index), and `guest_model_runtime.py` (model manifest verification and llama-server lifecycle). Reuse canonical schemas; do not create parallel Pydantic models for the same wire object.


# 30. Official references and evidence sources

Repository evidence inspected: `docs/reconciliation/BASELINE_2026-11-11.md`; `P4_ACCEPTANCE.md`; `workflo-ai-integration/README.md`; `worker/src/workflo_worker_host/guest_supervisor.py`; `worker/src/workflo_worker_host/protocol.py`; `worker/src/workflo_worker_host/manager.py`; and `worker/tests/test_guest_supervisor.py` from the inspected source snapshot. The latest 69 passed / 2 skipped count and guest-supervisor completion description are supplied by the project owner in the current update. The project owner’s update supersedes older baseline text that said the guest supervisor was absent.

- Firecracker production host setup: https://github.com/firecracker-microvm/firecracker/blob/main/docs/prod-host-setup.md

- Firecracker getting started / KVM requirements: https://github.com/firecracker-microvm/firecracker/blob/main/docs/getting-started.md

- Firecracker virtio-vsock design and kernel requirements: https://github.com/firecracker-microvm/firecracker/blob/main/docs/vsock.md

- Firecracker API specification (vsock device): https://github.com/firecracker-microvm/firecracker/blob/main/src/firecracker/swagger/firecracker.yaml

- Linux KVM API: https://www.kernel.org/doc/html/latest/virt/kvm/api.html

- Linux cgroup v2: https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html

- llama.cpp server API and schema-constrained JSON: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md

- GitHub self-hosted runner security and ephemeral runner guidance: https://docs.github.com/en/actions/reference/security/secure-use and https://docs.github.com/en/actions/reference/runners/self-hosted-runners

These references support implementation details and current platform behavior; the repository’s own versioned contracts and release workflows remain authoritative for Workflo-specific behavior. Re-check upstream requirements when pinning the final Firecracker and llama.cpp versions, because the supported configuration depends on the exact release artifacts.


# 31. Final recommendation

Finish Phase 3 in the order: harden directional protocol and capability semantics; wire the real vsock transport; pin and build the Firecracker/jailer/kernel/rootfs set; implement host-observed eight-check teardown; run all KVM seeds on a protected ephemeral KVM runner; retain and independently verify proof bundles. Do not close Gate B until those exact conditions pass.

Then execute Phase 4: freeze the four real GGUF artifacts and llama.cpp image identity; build the immutable serving artifact; package the model runtime for the guest; run deep/aggressive/reporting inference through the guest-local loopback server; validate schema/path/AST/compile and task-functional performance; complete the protected Gate 5 staging workflow with privacy, concurrency, rollback, redaction and receipt verification.

> **Decision / control:** Release rule: Phase 4 model acceptance is not a substitute for Gate B. A real model can pass inside a container and still fail the Workflo sandbox invariant. A microVM can boot and still fail model quality. Both proofs are required, bound to the same release commit and artifact manifest, before the combined product mode is ready.
