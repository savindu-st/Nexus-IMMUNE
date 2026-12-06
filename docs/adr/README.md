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

New decisions are added as ADR-0019 onward and linked from this index. A superseded ADR keeps
its file and gains a supersession note; it is never rewritten.
