# Phase 0 — Foundation: Implementation Plan

**Version 1.0** · **2026-12-01**

| Field | Value |
|---|---|
| Status | Implemented — see `docs/phases/phase-0-report.md` |
| Parent plan | `docs/implementation-plan.md` |
| Architecture | `docs/architecture.md` v3.1 |
| Phase | 0 — Foundation |
| Scheduling | Exit-gated; no calendar deadline |

> This plan turns Phase 0 of the delivery plan into executable work. `docs/architecture.md` remains normative for behavior and `contracts/` for syntax. If this plan conflicts with either, the architecture and contracts win.
>
> Implementation evidence is recorded in `docs/phases/phase-0-report.md`. The exit gate and Phase 1 handoff below were checked against that report.

## 1. Objective

Phase 0 builds the foundation everything else depends on:

- A clean repository with enforceable module boundaries.
- A strict, versioned event contract and OpenAPI skeletons.
- Pure domain types and the port interfaces that isolate infrastructure.
- A deterministic hashing and replay harness.
- A PostgreSQL baseline with per-module schemas, migrations, database roles and the approval invariant.
- CI, a Docker Compose skeleton, structured logging, health checks and baseline metrics.
- ADRs and documentation sufficient to start Phase 1 without re-litigating foundations.

Phase 0 is successful when a new developer can clone the repository, run one setup command, execute the test suite, start the Compose skeleton, and demonstrate that an unapproved stock write and an approval reuse are rejected by the database.

## 2. Scope

### 2.1 In scope

- Repository scaffold and dependency lock.
- Event schemas, JSON Schema validation, schema-version rules and fixtures.
- Gateway and Query OpenAPI skeletons with cursor pagination and RFC 7807 errors.
- Domain primitives, aggregate keys and the seven ports from §3.3.
- In-memory adapter stubs, a fake clock and PostgreSQL adapter skeletons.
- Canonical JSON, hashing, seed control and a run-manifest skeleton.
- PostgreSQL schemas, migration tooling, core tables and database roles.
- Approval/approval-use schema and the zero-unapproved-write database constraint.
- Append-only audit table with a hash chain.
- Trust-boundary grants, including no engine access to `sim_truth`.
- CI jobs for linting, typing, unit/property tests, contract tests, golden hashes, migrations, database invariants and Compose smoke.
- Compose skeleton with PostgreSQL, API, worker, control writer, simulator and UI placeholders.
- Structured logs, health/readiness endpoints, metrics skeleton and PII/forbidden-key checks.
- Initial ADRs, event-contract guide and developer quickstart.

### 2.2 Out of scope

- Real ingestion behavior, projections or obligations.
- Twin logic, watermarks, ticks, corrections or snapshots.
- Detection, calibration, cases, triage, capacity planning or learning.
- The full control-writer saga or any WMS integration.
- Simulator behavior beyond a stub.
- Evaluation harness, truth episodes, matcher, baseline or statistical reports.
- Streamlit product UI beyond a placeholder.
- Pilot authentication, TLS, secret manager or backup/PITR.
- Performance tuning, load testing or chaos engineering.
- Any stock-changing capability.

### 2.3 Assumptions and constraints

- Architecture v3.1 is accepted as the behavioral source of truth.
- The repository is trunk-based with short-lived branches and required CI checks.
- Python, `uv`, Docker/Compose and PostgreSQL are available to every developer.
- The demo is single-node and localhost-bound.
- No network is required at runtime.
- No operator, employee, user or device identifiers appear in inventory events.
- Approver identity is the documented exception and lives in a separate access-controlled audit table.
- There is no hard delivery deadline; exit criteria gate progress.

## 3. Deliverables and exit gate

| ID | Deliverable | Evidence |
|---|---|---|
| **D0.1** | Repository scaffold and tooling | `make setup`, lint and typecheck pass |
| **D0.2** | Event contract and JSON Schemas | `make test-contract` |
| **D0.3** | OpenAPI gateway and Query skeletons | OpenAPI lint and example validation |
| **D0.4** | Domain types and ports | Protocol tests and `import-linter` |
| **D0.5** | Determinism harness | `make test-golden` |
| **D0.6** | PostgreSQL schemas and migrations | `make migrate-check` |
| **D0.7** | Approval invariant | `make test-db-invariants` |
| **D0.8** | Audit hash chain | Chain-verification test |
| **D0.9** | Trust-boundary grants | Role and grant tests |
| **D0.10** | CI pipeline | Required checks green |
| **D0.11** | Compose skeleton | `make compose-smoke` |
| **D0.12** | Security and privacy baseline | Forbidden-key, free-text and secret scans |
| **D0.13** | Observability baseline | `/healthz`, `/readyz`, `/metrics` |
| **D0.14** | ADRs and documentation | Review and merge |

### Phase 0 exit gate

- [x] Golden-hash harness runs.
- [x] Contract tests are green.
- [x] An unapproved control-event insert fails.
- [x] Approval reuse fails.
- [x] `docker compose up` brings up the skeleton.
- [x] CI enforces the dependency rule.
- [x] Migrations apply cleanly to an empty database.
- [x] The audit hash chain verifies.
- [x] Engine roles cannot access `sim_truth`.
- [x] The full Phase 0 verification command passes.

## 4. Work breakdown

**Suggested ownership**

| Workstream | Lead role | Supporting roles |
|---|---|---|
| Repository, ports and database foundation | Platform and twin | Product and operations |
| Event and API contracts | Contracts/domain | Triage and control; simulator and evaluation |
| Determinism harness | Evaluation and statistics | Platform and twin |
| Approval invariant and RBAC | Triage and control | Security; platform and twin |
| CI, Compose and observability | Product and operations | Platform and twin |
| Threat model and privacy tests | Security | Triage and control; product and operations |

### 4.1 Governance and repository

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **A1** | Confirm Phase 0 scope, owners, gate and non-goals | Phase board and this plan reviewed | No unresolved scope question blocks A2 |
| **A2** | Create the repository scaffold | Directory layout, package markers, `.gitignore` | `tree` matches the approved layout |
| **A3** | Configure Python and dependency management | Pinned Python, `pyproject.toml`, `uv.lock`, `.python-version` | `uv sync --frozen` works from clean checkout |
| **A4** | Configure quality tooling | Ruff, formatter, mypy/pyright, pytest, Hypothesis, pre-commit | `make lint` and `make typecheck` pass |
| **A5** | Enforce module boundaries | `import-linter` contracts | A deliberate forbidden import fails CI |
| **A6** | Add developer commands | `Makefile` targets | `make help` lists setup, test, db and Compose targets |
| **A7** | Add repository guidance | `README.md`, contribution notes, branch/PR conventions | Quickstart works as written |

**Suggested repository additions to the architecture layout**

```text
immune/
├── contracts/
│   ├── events/                 # committed JSON Schema
│   └── openapi/                # gateway.v1.yaml, query.v1.yaml
├── migrations/
│   ├── gateway/
│   ├── ingestion/
│   ├── triage/
│   └── audit/
├── src/immune/
│   ├── domain/
│   ├── application/
│   ├── policy/
│   ├── detectors/
│   ├── memory/
│   ├── adapters/
│   │   ├── api/
│   │   ├── db/
│   │   ├── in_memory/
│   │   ├── clock/
│   │   ├── simulator/
│   │   └── wms/
│   ├── workers/
│   ├── eval/
│   └── ui/
├── tests/
│   ├── unit/
│   ├── property/
│   ├── integration/
│   │   ├── contract/
│   │   └── db/
│   ├── golden/
│   └── recovery/
└── docs/
    ├── adr/
    └── event-contract.md
```

### 4.2 Event and API contracts

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **B1** | Define the event envelope | `contracts/events/envelope.v1.schema.json` | Required fields, types, patterns and strictness documented |
| **B2** | Define event classes and all event types | Per-type schemas and discriminated unions | Every type in §5.2 has a schema; unknown fields are rejected |
| **B3** | Define decision events | `approval`, `rejection`, `outcome` schemas | No quantity fields; case/action references only |
| **B4** | Encode business rules | Schema constraints and fixtures | Quantities positive, timestamps UTC, no signed quantities, no free text |
| **B5** | Implement the idempotency contract | Fixtures and tests | Identical duplicate accepted; changed row with same sequence rejected |
| **B6** | Implement the correction contract | Fixtures and tests | `supersedes_event_id` must resolve; corrected re-export needs a new sequence |
| **B7** | Define schema evolution | Version policy and N-1 harness | Current and previous version accepted; unsupported version rejected |
| **B8** | Draft `docs/event-contract.md` | Human-readable contract guide | Examples validate against the committed schemas |
| **B9** | Draft gateway OpenAPI | `contracts/openapi/gateway.v1.yaml` | Event submission, health, readiness, RFC 7807 errors |
| **B10** | Draft Query OpenAPI | `contracts/openapi/query.v1.yaml` | Case, evidence, plan and metrics endpoints; cursor pagination |
| **B11** | Add contract tests and drift checks | Contract suite | Schema/model drift and OpenAPI example failures break CI |

**Event classes and types to cover**

| Class | Types |
|---|---|
| Observation | `receipt`, `putaway`, `move`, `allocate`, `deallocate`, `pick`, `return`, `count`, `temperature` |
| Control | `adjustment`, `quarantine`, `release`, `freeze`, `unfreeze` |
| Clock | `tick`, `source_heartbeat` |
| Decision | `approval`, `rejection`, `outcome` |

**Contract rules to make executable**

- The producer payload excludes `ingested_at`; the gateway adds it to the stored event record.
- Live events use UUIDv7; simulated events use UUIDv5 from `(run_id, source_id, source_seq)`.
- `(run_id, source_id, source_seq)` is unique.
- A real WMS adapter derives a stable `source_seq` from a transaction ID or monotonic export cursor; a re-export is an idempotent duplicate.
- Duplicate canonical bytes return success with `duplicate: true`; changed bytes return 422.
- Corrections use a new `source_seq` and a resolvable `supersedes_event_id`.
- No `operator_id`, `employee_id`, `user_id`, `device_id` or free-text field exists anywhere.
- `source_id` identifies a logical feed, not a person or device; `device_class` is for source health only.
- `task_id`, `order_id`, `line_id` and `source_ref` are opaque HMAC strings where they can be joined to people; the per-run HMAC secret stays outside the engine.
- Task references used for substitution detection are hashed with the same per-run secret so joins still work inside the run.
- Quantities are positive `Decimal(18,3)` strings; direction comes from the event type or `adjustment.direction`.
- The Decimal context and rounding mode are fixed, documented and tested.
- `count` carries an absolute `observed_qty` and writes no stock.
- Timestamps are timezone-aware UTC.
- `schema_version` is per event type; additive fields only within a major version.
- Breaking changes require a new major and an upcaster.

**OpenAPI minimum**

- Gateway: `POST /v1/events`, `GET /healthz`, `GET /readyz`.
- Query: cases, case detail, evidence, plans and run metrics.
- Cursor pagination: `limit`, opaque `cursor`, `next_cursor`; stable ordering.
- Errors: RFC 7807 `application/problem+json` with `type`, `title`, `status`, `detail`, `instance`, `code` and `trace_id`.
- Rate limiting: 429 and 503 responses carry retry metadata.
- Versioning: URL major version; N-1 compatibility documented.
- Security schemes: bearer/OIDC for pilot; the demo auth mode is explicit and not silently insecure.

### 4.3 Domain model and ports

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **C1** | Define domain primitives | IDs, quantities, timestamps, event classes, errors | Unit tests cover validation and normalization |
| **C2** | Define aggregate keys and versions | Aggregate key types and expected-version command shape | Keys match §3.7 and §5.3 |
| **C3** | Define the seven ports | Protocol interfaces and semantic docstrings | In-memory stubs satisfy every protocol |
| **C4** | Implement in-memory stubs | Event sink/source, state, case, artifact, clock, WMS writer | Usable by golden and contract tests |
| **C5** | Add PostgreSQL adapter skeletons | Connection factory, health check, repository shells | Importable; no domain behavior |
| **C6** | Add domain/port tests | Unit tests and protocol checks | Ports are replaceable without domain changes |

**Port minimums**

| Port | Minimum responsibility |
|---|---|
| `Clock` | Return an aware UTC time; fake/log-backed implementations are deterministic |
| `EventSource` | Read ordered events by run and cursor; report head |
| `EventSink` | Append single/batch events; return duplicate status; idempotent |
| `StateRepository` | Load/save aggregate with expected version; snapshot/restore hooks |
| `CaseRepository` | Create/get/update case with expected version; list open cases |
| `ArtifactStore` | Content-addressed put/get/exists |
| `WmsWriter` | Write a command with an idempotency key; query command state; Phase 0 stub only |

Domain code must not read wall-clock time, files, environment variables or the database. `application` may orchestrate ports. `adapters` implement ports. `ui` calls the API only.

### 4.4 Determinism harness

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **D1** | Implement canonical JSON | RFC 8785 JCS canonicalizer | Published test vectors pass |
| **D2** | Define serialization rules | Decimal, timestamp, UUID and null rules | No floats in hashed domain records |
| **D3** | Implement hash functions | Event, state, action-log and audit-entry hashes | SHA-256, stable output, documented inputs |
| **D4** | Define hash scope | `docs/adr/` entry and docstrings | Wall-clock fields are excluded; finalized decisions only |
| **D5** | Add seed and environment control | `seed_everything`, CI env settings | Repeated runs reproduce hashes |
| **D6** | Add run-manifest skeleton | JSON schema and generator stub | Includes seed, config hash, code version, schema versions and artifact hashes |
| **D7** | Add golden fixtures | Event and action-log fixtures with expected hashes | `make test-golden` passes |
| **D8** | Add mutation tests | Excluded field changes hash? Included field changes hash? | Both behaviors are asserted |

**Hash scope**

| Hash | Inputs | Excludes | Used by |
|---|---|---|---|
| Event hash | Envelope and payload | `ingested_at`, wall-clock metadata | Idempotency comparison |
| State hash | Canonical aggregate fields | `updated_at`, `live_updated_at` | Snapshot and replay checks |
| Action-log hash | Finalized cases, tasks, approvals, control commands, outcomes and evidence | Wall-clock fields; provisional records by default | `make verify-replay` |
| Audit-entry hash | Previous hash plus canonical audit payload | Nothing in the payload | Audit-chain verification |

### 4.5 Database foundation and invariants

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **E1** | Design schemas, roles and grants | ADR and role matrix | Least privilege is documented and testable |
| **E2** | Set up migrations | Per-module Alembic configuration | `make migrate-check` applies from empty |
| **E3** | Create baseline ingestion tables | `run`, `event_log`, `ingest_reject`, `state_snapshot`, `raw_event_archive` | Constraints and indexes exist |
| **E4** | Create approval tables | `triage.approval`, `triage.approval_use` | Immutable approval; single-use reservation |
| **E5** | Create the control-event guard | Trigger/constraint on `event_log` | Unapproved or mismatched control events fail |
| **E6** | Create the audit chain | `audit.audit_log`, verifier function | Append-only and chain verification pass |
| **E7** | Create approver identity storage | `audit.approval_identity` | Separately access-controlled; not on evidence |
| **E8** | Enforce trust boundaries | Grants for app, control writer, simulator, eval, audit, read-only | Engine cannot read `sim_truth` |
| **E9** | Add database invariant tests | DB test suite | All approval, immutability and role tests pass |
| **E10** | Add retention/archive metadata | Archive table and policy placeholders | No raw event is deleted before archive |

**Baseline schemas**

| Schema | Phase 0 tables | Purpose |
|---|---|---|
| `gateway` | Empty or API-client skeleton | Authentication and rate-limit ownership |
| `ingestion` | `run`, `event_log`, `ingest_reject`, `state_snapshot`, `raw_event_archive` | Event ledger and recovery metadata |
| `triage` | Minimal `case`, `approval`, `approval_use`, `control_command` | Approval and control boundary |
| `audit` | `audit_log`, `approval_identity` | Tamper evidence and identity isolation |
| `ops` | `worker_cursor`, `dead_letter` placeholders | Recovery and operational state |
| `sim_truth` | Schema only | Sealed simulator truth; no engine access |
| `twin`, `learning`, `query` | Schemas only | Reserved for later phases |

**Database conventions**

- One schema per module; no cross-schema joins.
- Every applicable index leads with `run_id`.
- JSONB only for evidence payloads, model parameters and policy snapshots.
- Event payload fields are normalized columns; the original raw event is archived separately.
- `event_log` stores an internal canonical hash for idempotency comparison.
- `state_snapshot` stores canonical `BYTEA`, not JSONB.
- Approvals are immutable; `approval_use` has one row per approval.
- Audit is append-only and hash-chained.
- `audit.audit_log` stores `audit_id`, `run_id`, `seq`, `occurred_at`, `event_type`, `actor_role`, canonical payload bytes, `prev_hash` and `entry_hash`; `(run_id, seq)` is unique.
- Migrations are per module and expand/contract.

**Minimum approval tables**

| Table | Key columns | Constraints |
|---|---|---|
| `triage.approval` | `approval_id`, `run_id`, `case_id`, `action_level`, `action_type`, `target_hash`, `parameters_hash`, `policy_version`, `requested_by_ref`, `approved_by_ref`, `approved_by_role`, `expires_at`, `created_at` | Primary key on `approval_id`; L3/L4 only; role matrix; requester ≠ approver; no update/delete |
| `triage.approval_use` | `approval_id`, `reserved_at`, `consumed_at`, `command_id` | Primary key and foreign key on `approval_id`; unique `command_id`; one-way consumption; no delete |
| `ingestion.event_log` | Internal `approval_id`, `control_target_hash`, `control_parameters_hash` | Present only for control events; trigger checks binding |
| `audit.approval_identity` | Identity reference, role, access metadata | Restricted grants; not joined to inventory events |

`requested_by_ref` is a system/role reference for the triage requester, not an operator identity. Only the approver reference resolves to the separately access-controlled approval audit.

**Approval invariant**

The minimum enforcement chain:

1. Triage creates an immutable `triage.approval` bound to `(case_id, action_level, action_type, target_hash, parameters_hash, policy_version)` with `expires_at`.
2. The control writer inserts one `triage.approval_use` row and sets `reserved_at`. The database allows this only if the approval is unused and the reservation is before expiry.
3. The control writer calls the WMS and, on acknowledgement, consumes the reservation and appends the control event in one transaction.
4. A trigger on `event_log` rejects a control event unless:
   - `approval_id` is present;
   - the approval exists in the same run;
   - target and parameter hashes match the approval;
   - `approval_use.consumed_at` is set;
   - the reservation was made before expiry (consumption may occur later);
   - the action type is compatible;
   - the approver role is allowed for the action level.
5. Additional triggers prevent approval updates/deletes, approval-use deletes and any approval-use update other than the single null-to-consumed transition, and audit updates/deletes.
6. Role checks enforce separation of duties: the requester cannot approve, and an admin cannot approve a stock write.

The control event's internal target and parameter hashes are set by the trusted control writer. The database enforces the binding and single-use state; the application computes the canonical hashes. The approval guard is a database constraint path, not an application read path; application code does not join across schemas.

### 4.6 CI

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **F1** | Add CI workflow | Pull-request and main-branch pipeline | Required checks are configured |
| **F2** | Add static checks | Lint, format, typecheck, import-linter | Failures block merge |
| **F3** | Add test jobs | Unit, property, contract, golden | Failures block merge |
| **F4** | Add database jobs | PostgreSQL service, migrations, approval invariants, roles | Failures block merge |
| **F5** | Add Compose smoke | Build and start the skeleton, probe health, tear down | Passes on a clean runner |
| **F6** | Add security checks | Secret scan, dependency audit, forbidden-field test | Failures block merge |
| **F7** | Publish artifacts | Coverage, contract report, golden hash, migration log | Available for review |

**Required CI jobs**

| Job | Runs |
|---|---|
| `lint` | Ruff, formatting, OpenAPI lint |
| `typecheck` | mypy or pyright |
| `unit` | Domain, ports and utility tests |
| `property` | Hypothesis tests for quantities, IDs and hashing |
| `contract` | JSON Schema, OpenAPI, N-1 compatibility, forbidden fields |
| `golden` | Canonical JSON vectors, hash stability, mutation tests |
| `db` | Migrations, approval invariants, audit chain, grants |
| `compose` | `docker compose up --wait`, health probes, teardown |
| `security` | Secret scan and dependency audit |

Set `PYTHONHASHSEED=0` and single-thread BLAS variables in CI and the reference container.

### 4.7 Compose skeleton

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **G1** | Add Dockerfiles | Multi-stage, non-root, pinned base images | Images build from clean checkout |
| **G2** | Add Compose services | PostgreSQL, migrate, API, worker, control writer, simulator, UI | All health checks pass |
| **G3** | Add configuration | `.env.example`, localhost binding, no committed secrets | `docker compose config` is valid |
| **G4** | Add smoke script | `make compose-smoke` | Starts, probes, tears down, returns non-zero on failure |
| **G5** | Document developer workflow | README quickstart | A new developer can run it |

**Compose services**

| Service | Phase 0 behavior |
|---|---|
| `postgres` | Persistent volume; health check; localhost-only port |
| `migrate` | One-shot `alembic upgrade head` across modules |
| `api` | Stub health/readiness and OpenAPI endpoints |
| `worker` | Starts and idles; no event processing |
| `control-writer` | Shadow-mode stub; no WMS credentials |
| `simulator` | Starts and emits nothing |
| `ui` | Placeholder page; no product UI |

No service may perform a stock-changing action in Phase 0.

### 4.8 Security, privacy and observability

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **H1** | Define RBAC roles | Role enum and matrix | Roles match §11.2 |
| **H2** | Add PII/forbidden-field tests | Schema and fixture scanner | Forbidden keys and free text fail |
| **H3** | Add secret scanning | CI job and `.gitignore` | No secret in repo or image |
| **H4** | Add structured logging | JSON logger with correlation fields | Logs carry run/source/case/event IDs, no PII |
| **H5** | Add health and metrics endpoints | `/healthz`, `/readyz`, `/metrics` | Compose probes succeed |
| **H6** | Write the threat model | Local demo versus pilot | Trust boundaries, approver-identity exception and no-worker-metrics rule documented |

**RBAC roles**

`viewer`, `supervisor`, `controller`, `QA`, `manager`, `admin`.

The Phase 0 role matrix must encode:

- viewer: read only.
- supervisor: assign L1/L2.
- controller: L2 counts; approve L3.
- QA: approve L3.
- manager: approve L3/L4.
- admin: users/config only; cannot approve stock writes.
- Requester cannot approve their own action.

### 4.9 Documentation and ADRs

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **I1** | Create ADR index | `docs/adr/README.md` | Index links every ADR |
| **I2** | Write initial ADRs | ADRs listed below | Reviewed and accepted |
| **I3** | Write the event-contract guide | `docs/event-contract.md` | Examples and rules match schemas |
| **I4** | Write the determinism note | ADR or `docs/determinism.md` | Hash scope and exclusions are explicit |
| **I5** | Write the Phase 0 verification report | `docs/phases/phase-0-report.md` or PR evidence | Links tests, CI run and manual demos |

**Initial ADR set**

| ADR | Subject |
|---|---|
| ADR-0001 | Phase-gated delivery and no hard deadline |
| ADR-0002 | Python runtime, `uv`, lint/type/test tooling |
| ADR-0003 | Event contract source, strictness and N-1 schema evolution |
| ADR-0004 | Canonical JSON, hash algorithm and hash scope |
| ADR-0005 | PostgreSQL schemas, migrations and database roles |
| ADR-0006 | Approval binding and zero-unapproved-write enforcement |
| ADR-0007 | OpenAPI versioning, cursor pagination and RFC 7807 errors |
| ADR-0008 | Compose skeleton and reference container |
| ADR-0009 | Trust boundaries and `sim_truth` isolation |

### 4.10 Verification and exit review

| ID | Task | Output | Acceptance |
|---|---|---|---|
| **J1** | Run the full verification command | `make verify-phase0` output | All checks pass |
| **J2** | Demonstrate the approval failures | SQL/psql transcript | Unapproved insert and reuse both fail |
| **J3** | Run the Compose smoke test | Log and health output | Skeleton starts and stops cleanly |
| **J4** | Review ADRs and contracts | Review notes | Architecture, security and control owners sign off |
| **J5** | Create the Phase 1 handoff | Handoff checklist and backlog | Phase 1 entry criteria met |

## 5. Sequencing and critical path

Work is dependency-ordered. The waves below are not calendar estimates.

| Wave | Work | Outcome |
|---|---|---|
| **Wave 1** | A1–A4, B1, C1, F1, I1 | Repository, tooling, envelope, domain primitives, CI skeleton |
| **Wave 2** | A5–A7, B2–B4, C2–C3, D1–D2, E1–E2 | Contracts, ports, canonical JSON, schema/role design |
| **Wave 3** | B5–B8, C4–C6, D3–D5, E3–E5, H1–H3 | Type schemas, in-memory adapters, hashing, baseline tables, approval guard |
| **Wave 4** | B9–B11, D6–D8, E6–E10, F2–F5, G1–G3, I2–I4 | OpenAPI, golden fixtures, audit, trust boundaries, CI, Compose |
| **Wave 5** | G4–G5, H4–H6, J1–J5 | Smoke test, observability, threat model, exit review |

**Critical path:** A → B1 → B2 → E1 → E2 → E3 → E4 → E5 → F4 → J1.

Parallel tracks:

- Domain ports (C) can proceed once the envelope (B1) is stable.
- Determinism (D) can proceed alongside schema work and does not depend on the database.
- CI (F) should start in Wave 1 and grow with each test suite.
- Compose (G) can start once the migration target and service stubs exist.
- Documentation (I) runs continuously; the verification report is written last.

## 6. Test plan

### 6.1 Contract tests

| ID | Test | Expected |
|---|---|---|
| C-01 | Valid event of every type | Accepted |
| C-02 | Unknown envelope field | Rejected |
| C-03 | Unknown payload field | Rejected |
| C-04 | Signed quantity | Rejected |
| C-05 | Non-UTC timestamp | Rejected |
| C-06 | Operator, employee, user or device ID key | Rejected |
| C-07 | Free-text note or annotation | Rejected |
| C-08 | Duplicate canonical event | Accepted as `duplicate: true` |
| C-09 | Changed event with same sequence | Rejected with 422 |
| C-10 | Correction with unresolved supersession target | Rejected |
| C-11 | Previous schema version | Accepted under N-1 policy |
| C-12 | Unsupported schema version | Rejected |
| C-13 | OpenAPI examples | Validate against component schemas |
| C-14 | OpenAPI lint | No errors |

### 6.2 Determinism tests

| ID | Test | Expected |
|---|---|---|
| D-01 | RFC 8785 published vectors | Match |
| D-02 | Same object serialized twice | Identical bytes and hash |
| D-03 | Different key insertion order | Same hash |
| D-04 | Excluded wall-clock field changes | Hash unchanged |
| D-05 | Included decision field changes | Hash changes |
| D-06 | Decimal and timestamp normalization | Stable canonical representation |
| D-07 | Golden event fixture | Expected hash |
| D-08 | Golden action-log fixture | Expected hash |
| D-09 | Seed reset between runs | Repeatable random inputs |

### 6.3 Database and invariant tests

| ID | Test | Expected |
|---|---|---|
| DB-01 | Migrations from empty database | Success |
| DB-02 | Duplicate `(run_id, source_id, source_seq)` | Rejected |
| DB-03 | Control event with no approval | Rejected |
| DB-04 | Control event with wrong target/parameter hash | Rejected |
| DB-05 | Control event whose approval was reserved after expiry | Rejected |
| DB-05b | Reservation before expiry, consumption after expiry | Accepted |
| DB-06 | Approval reuse | Rejected |
| DB-07 | Two pending commands for one approval | Rejected |
| DB-08 | Requester approves own action | Rejected |
| DB-09 | Admin approves a stock write | Rejected |
| DB-10 | Wrong role for L3 or L4 | Rejected |
| DB-11 | Update or delete an approval | Rejected |
| DB-12 | Delete approval use or change its reserved fields | Rejected |
| DB-13 | Update or delete audit rows | Rejected |
| DB-14 | Audit chain verification | Passes |
| DB-15 | Engine role reads `sim_truth` | Permission denied |
| DB-16 | Application role deletes `event_log` | Denied |

### 6.4 Operational tests

| ID | Test | Expected |
|---|---|---|
| O-01 | `import-linter` forbidden import | Fails |
| O-02 | `docker compose up --wait` | All services healthy |
| O-03 | `/healthz` and `/readyz` | 200 |
| O-04 | `/metrics` | Valid metrics payload |
| O-05 | Logs from a synthetic request | Required IDs present; no PII |
| O-06 | Secret scan | Clean |
| O-07 | `make verify-phase0` | Passes |

## 7. Acceptance evidence

Phase 0 is complete when all of the following exist and are linked from the phase report:

1. **Repository and tooling**
   - Clean-checkout setup works.
   - Lint, typecheck and import rules pass.

2. **Contracts**
   - All event types have strict schemas.
   - Contract tests pass.
   - OpenAPI skeletons lint and validate.
   - N-1 schema harness runs.

3. **Determinism**
   - JCS vectors pass.
   - Golden hashes are stable.
   - Wall-clock exclusion tests pass.
   - Run-manifest skeleton is generated.

4. **Database**
   - Migrations apply from empty.
   - Approval/approval-use constraints exist.
   - A control event without an approval fails.
   - An approval reuse fails.
   - A reservation made after approval expiry fails.
   - A reservation made before expiry remains valid for its pending command.
   - The audit chain verifies.
   - Engine roles cannot read `sim_truth`.

5. **CI and Compose**
   - Required CI checks are green.
   - `docker compose up` starts the skeleton.
   - `make compose-smoke` passes.
   - `/healthz`, `/readyz` and `/metrics` respond.

6. **Documentation**
   - Initial ADRs are merged.
   - `docs/event-contract.md` is complete.
   - The Phase 0 verification report links evidence.

### Manual demonstration script

The phase review should include a transcript showing:

```text
1. Insert an adjustment control event without approval_id.
   → database error: CONTROL_WITHOUT_APPROVAL

2. Create an approval and consume its approval_use row.
   → success

3. Insert a second control event using the same approval_id.
   → database error: APPROVAL_ALREADY_CONSUMED

4. Insert a control event whose parameter hash does not match the approval.
   → database error: APPROVAL_HASH_MISMATCH

5. Attempt to UPDATE triage.approval.
   → database error: APPROVAL_IMMUTABLE

6. Attempt to DELETE FROM audit.audit_log.
   → database error: AUDIT_APPEND_ONLY
```

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Event schema under-specified | Phase 1 rework | Review with twin and simulator owners; fixtures for every type |
| Schema churn after Phase 2 freeze | Replay breakage | Freeze at Phase 2; version bump and upcaster |
| Approval invariant too weak | Safety failure | Database trigger, role checks and negative tests |
| Approval invariant too rigid | Blocks Phase 5 | Keep the schema bound to the documented tuple; record exceptions in ADR-0006 |
| Database roles misconfigured | Privacy or trust-boundary breach | Grant matrix tests; no engine access to `sim_truth` |
| Canonical JSON edge cases | Non-deterministic replay | RFC 8785 vectors; Decimal/timestamp rules; mutation tests |
| CI too slow | Developer friction | Split jobs, cache dependencies, keep Compose smoke minimal |
| Compose drift | Demo fails later | Smoke test in CI from Phase 0 |
| Overbuilding | Delays Phase 1 | Stubs only; non-goals enforced |
| Secrets or PII in fixtures | Security incident | Secret scan and forbidden-field tests |
| Migration conflicts | Deployment failure | Per-module Alembic; migrate from empty in CI |

## 9. Phase 1 handoff

Phase 1 may start when:

- [x] The event contract is reviewed and stable for Phase 1; final freeze occurs at the start of Phase 2.
- [x] Domain types and ports are stable enough for the vertical slice.
- [x] The in-memory adapters satisfy the port protocols.
- [x] The PostgreSQL baseline and approval guard are merged.
- [x] The golden-hash harness is callable from tests and CI.
- [x] Compose starts the skeleton.
- [ ] CI required checks are enforced (workflow exists; enable branch protection in the repository).
- [x] ADRs 0003–0007 and 0009 are accepted.
- [x] The Phase 0 verification report is linked.
- [x] Phase 1 backlog has one scenario, one rule, one case and a stub control writer.

## 10. Suggested implementation defaults

These are implementation choices to confirm in the ADR set, not changes to the architecture:

| Area | Suggested default |
|---|---|
| Runtime | Python 3.12, pinned in `.python-version` and `pyproject.toml` |
| Dependencies | `uv` with a committed lock file |
| Lint/format | Ruff |
| Types | mypy or pyright; choose one in ADR-0002 |
| Tests | pytest, Hypothesis |
| Database | PostgreSQL 16, pinned image |
| DB access | synchronous SQLAlchemy Core plus psycopg |
| Migrations | Alembic per module, expand/contract |
| JSON Schema | Generated from Pydantic boundary models, committed and drift-checked |
| OpenAPI | Authored YAML, linted and example-validated |
| Hashing | RFC 8785 JCS plus SHA-256 |
| CI | Team CI provider; GitHub Actions as the default example |
| Demo auth | Static RBAC; OIDC only for pilot |
| Archive | Local filesystem in demo; S3-compatible behind `ArtifactStore` in pilot |
