# Architecture Decision Records

ADRs record decisions that are hard to reverse or that later phases must not re-litigate.
Each ADR is short: context, decision, consequences and references. The architecture
(`docs/architecture.md`) remains normative for behaviour; contracts are normative for
syntax.

| ADR | Subject | Status |
|---|---|---|
| [ADR-0001](0001-phase-gated-delivery.md) | Phase-gated delivery and no hard deadline | Accepted |
| [ADR-0002](0002-python-runtime-tooling.md) | Python runtime, `uv`, lint/type/test tooling | Accepted |
| [ADR-0003](0003-event-contract.md) | Event contract source, strictness and N-1 evolution | Accepted |
| [ADR-0004](0004-canonical-json-hashing.md) | Canonical JSON, hash algorithm and hash scope | Accepted |
| [ADR-0005](0005-postgresql-schemas-migrations.md) | PostgreSQL schemas, migrations and roles | Accepted |
| [ADR-0006](0006-approval-binding.md) | Approval binding and zero-unapproved-write enforcement | Accepted |
| [ADR-0007](0007-openapi-contract.md) | OpenAPI versioning, cursor pagination and RFC 7807 | Accepted |
| [ADR-0008](0008-compose-reference-container.md) | Compose skeleton and reference container | Accepted |
| [ADR-0009](0009-trust-boundaries.md) | Trust boundaries and `sim_truth` isolation | Accepted |
| [ADR-0010](0010-phase1-vertical-slice.md) | Phase 1 deterministic IDs, snapshot-backed twin, immutable evidence and shadow control | Accepted |
| [ADR-0011](0011-event-contract-freeze.md) | Event-contract v1 freeze and Phase 2 hash scopes | Accepted |
| [ADR-0012](0012-clocks-watermarks.md) | Two clocks, tick ownership, watermarks and source health | Accepted |
| [ADR-0013](0013-corrections-recovery.md) | Canonical ordering, snapshot checkpoints and correction replay | Accepted |
| [ADR-0014](0014-normalized-twin.md) | Normalized twin storage and Phase 1 migration | Accepted |
| [ADR-0015](0015-simulator-truth-boundary.md) | Simulator truth boundary, noise profiles and dataset contract | Accepted |
| [ADR-0016](0016-truth-episodes-matcher-holdout.md) | Truth episodes, matcher, metrics and holdout policy | Accepted |
| [ADR-0017](0017-detection-artifacts-and-evidence.md) | Detection boundary, immutable artifacts, registry and evidence contract | Accepted |
| [ADR-0018](0018-baseline-calibration-tournament.md) | Baseline hierarchy, robust score, calibration and tournament | Accepted |
| [ADR-0019](0019-case-lifecycle.md) | Case lifecycle, episode identity, cooldown and suppression | Accepted |
| [ADR-0020](0020-capacity-triage.md) | Capacity-constrained triage, guardrails and plan hash scope | Accepted |
| [ADR-0021](0021-approval-control-saga.md) | Approval workflow and control-writer saga | Accepted |
| [ADR-0022](0022-assisted-mode-go-no-go.md) | Assisted-mode go/no-go: stub GO, real-WMS NO-GO | Accepted |
| [ADR-0023](0023-learning-labels-and-boundary.md) | Learning labels, mode boundary and truth isolation | Accepted |
| [ADR-0024](0024-fitness-and-signature-memory.md) | Fitness, attribution and signature memory | Accepted |
| [ADR-0025](0025-learning-checkpoints-and-promotion.md) | Learning checkpoints, promotion, rollback and retirement | Accepted |
| [ADR-0026](0026-random-audits-and-ipw.md) | Risk-stratified random audits and IPW | Accepted |
| [ADR-0027](0027-preregistration-and-holdout-unseal.md) | Pre-registration and one-time detection-holdout unseal | Accepted |
| [ADR-0028](0028-archive-retention-and-recovery.md) | Archive, retention, dead-letter replay and projection rebuild | Accepted |
| [ADR-0029](0029-scale-statistics-and-multiplicity.md) | Scale statistics, design effect and multiplicity | Accepted |
| [ADR-0030](0030-learning-scale-worker.md) | Learning scale-worker decision | Accepted |
| [ADR-0031](0031-console-and-query-contract.md) | Operator console and Query API contract | Accepted (runtime superseded by ADR-0038) |
| [ADR-0032](0032-real-wms-adapters.md) | Real-WMS read/write adapters and fake-WMS evidence | Accepted |
| [ADR-0033](0033-pilot-identity-transport-secrets.md) | Pilot OIDC, RBAC, TLS, secrets and audit anchoring | Accepted |
| [ADR-0034](0034-audit-anchor-backup-retention.md) | Audit anchor, retention scheduling and backup/restore | Accepted |
| [ADR-0035](0035-projection-swap.md) | Maintenance-window projection swap | Accepted |
| [ADR-0036](0036-scenario-player.md) | Deterministic demo scenario player | Accepted |
| [ADR-0037](0037-assisted-mode-and-lot-expiry.md) | Final assisted-mode GO/NO-GO and lot-expiry deferral | Accepted |
| [ADR-0038](0038-react-operator-console.md) | React operator console with a Python BFF | Accepted |

New decisions are added as ADR-0031 onward and linked from this index. A superseded ADR keeps
its file and gains a supersession note; it is never rewritten.
