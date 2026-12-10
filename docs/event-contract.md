# IMMUNE Event Contract v1

**Status:** **Frozen** (2026-12-06). Manifest: `contracts/events/v1-freeze.json`.
Any change after the freeze requires a version bump, an upcaster and an accepted ADR.
**Normative syntax:** `contracts/events/*.v1.schema.json`
**Executable source:** `src/immune/domain/events.py`
**Behaviour:** `docs/architecture.md` §5
**Phase 5 note:** triage uses the existing `approval`, `rejection`, `outcome` and control
events. Plan, approval-saga and reconciliation state live in `triage` tables and the audit
chain; no event field is added in Phase 5.

The event log is the system of truth. Everything else — twin state, cases, evidence,
detectors — is rebuildable from it. This guide explains the rules a producer must satisfy;
the committed JSON Schema is the machine-readable check.

## 1. Envelope

Every event is one flat JSON object: envelope fields plus the type-specific payload. There
is no nested `payload` object.

| Field | Type | Required | Rules |
|---|---|---:|---|
| `event_id` | UUID string | yes | UUIDv7 for live events; UUIDv5 from `(run_id, source_id, source_seq)` for simulated events |
| `run_id` | string | yes | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$` |
| `type` | string enum | yes | one of the types in §3 |
| `event_class` | string enum | yes | `observation`, `control`, `clock`, `decision`; must match `type` |
| `occurred_at` | string | yes | ISO-8601 UTC, `Z` suffix, no offset |
| `source_id` | string | yes | logical feed (`wms.receiving`, `clock`), never a person or device |
| `source_seq` | integer | yes | monotonic per `(run_id, source_id)`, `>= 0` |
| `schema_version` | integer | yes | `1` in this release; per event type |
| `supersedes_event_id` | UUID or null | yes | null for a new event; must resolve for a correction |
| `device_class` | string enum | no | `handheld`, `fixed_scanner`, `sensor`, `manual`; source health only |
| `task_id`, `order_id`, `line_id`, `source_ref` | string | no | `hmac-sha256:<64 hex>`; never a raw business or personal identifier |
| `serial` | string | no | opaque serial token used only to populate `twin.stock_serial`; unique per run |

The gateway adds `ingested_at` to the stored record. Producers do not send it, and it is
never part of the event hash.

Unknown envelope fields are rejected. Optional fields are omitted when absent; a null value
for an optional field is treated as absent in the canonical hash.

## 2. Global rules

- **No operator, employee, user or device IDs.** No `device_id`. `source_id` is a feed.
- **No free text anywhere.** Notes, annotations, comments and descriptions do not exist.
  Reason codes are enumerated. Detector explanations are templates.
- **Pseudonymous references.** Business identifiers that can be joined to people are HMACed
  with a per-run secret held outside the engine; the same secret is used for task references
  so joins still work inside a run.
- **Positive quantities, decimal strings.** `qty` is a positive `Decimal(18,3)` string with
  no sign and no exponent. Direction comes from the event type or
  `adjustment.direction ∈ {increase, decrease}`. Floats, negative values and signed strings
  are rejected.
- **Count observations.** `observed_qty` is an absolute `Decimal(18,3)` string and is the
  one quantity that may be `0.000`: a count of an empty location is legitimate. Negative
  observations are rejected. `count` writes no stock.
- **Timestamps** are timezone-aware UTC. `occurred_at` is source time; `ingested_at` is
  receipt time and is excluded from decisions and hashes.
- **Decimal context.** Precision 28, rounding `ROUND_HALF_UP`, fixed scale 3 for quantities
  and 2 for temperatures. See ADR-0004.
- **The event log is append-only.** Corrections append; they never update the original.

## 3. Event types

| Class | Type | Required payload fields | Optional payload |
|---|---|---|---|
| observation | `receipt` | `gtin`, `lot_id`, `to_location`, `qty`, `uom` | `expiry` |
| observation | `putaway` | `gtin`, `lot_id`, `from_location`, `to_location`, `qty`, `uom` | — |
| observation | `move` | `gtin`, `lot_id`, `from_location`, `to_location`, `qty`, `uom` | — |
| observation | `allocate` | `gtin`, `lot_id`, `location`, `order_id`, `line_id`, `qty`, `uom` | — |
| observation | `deallocate` | `gtin`, `lot_id`, `location`, `order_id`, `line_id`, `qty`, `uom` | — |
| observation | `pick` | `gtin`, `lot_id`, `from_location`, `qty`, `uom` | — |
| observation | `return` | `gtin`, `lot_id`, `to_location`, `qty`, `uom` | — |
| observation | `count` | `gtin`, `lot_id`, `location`, `observed_qty`, `uom` | — |
| observation | `temperature` | `lot_id`, `location`, `temp_c` | `gtin` |
| control | `adjustment` | `gtin`, `lot_id`, `location`, `qty`, `uom`, `direction`, `approval_id` | — |
| control | `quarantine` | `lot_id`, `location`, `approval_id` | `gtin` |
| control | `release` | `lot_id`, `location`, `approval_id` | `gtin` |
| control | `freeze` | `location`, `approval_id` | — |
| control | `unfreeze` | `location`, `approval_id` | — |
| clock | `tick` | — | — |
| clock | `source_heartbeat` | — | — |
| decision | `approval` | `case_id`, `approval_id`, `action_level`, `action_type`, `policy_version` | — |
| decision | `rejection` | `case_id`, `reason_code` | `approval_id` |
| decision | `outcome` | `case_id`, `outcome` | `reason_code` |

Common optional envelope references (`task_id`, `order_id`, `line_id`, `source_ref` and
`serial`) are available on every event but should only be present when the source provides
them. `serial` is optional because many feeds do not expose item-level identity.

`tick` must use `source_id = "clock"` and `source_seq = tick_index`. Ticks are the only
clock events that advance simulated time; heartbeat events only prove liveness.

`location`, `from_location` and `to_location` use `^[A-Z0-9][A-Z0-9._-]{0,63}$`.
`gtin` is 8–14 digits. `lot_id` and `serial` are opaque tokens. `uom` is one of `EA`,
`CASE`, `KG`, `L`, `M`. `temp_c` is a signed decimal string with two places in `[-100, 99.99]`.

**Decision events carry references only.** They deliberately have no `gtin`, `qty`,
`observed_qty` or stock semantics. They are recorded inputs to replay, not inferred facts.
Human approvals are appended in canonical order and injected at the same position on replay;
wall-clock approval times are outside the hash.

## 4. Idempotency

`(run_id, source_id, source_seq)` is unique at the database and in the in-memory adapter.

- Re-sending **canonically identical** bytes returns success with `duplicate: true` and
  changes nothing (HTTP 200).
- Re-sending **different** bytes with the same sequence is a contract violation (HTTP 422,
  code `EVENT_SEQUENCE_CONFLICT`), never a silent update.
- A real WMS adapter derives `source_seq` from a stable transaction ID or export cursor so a
  re-export is an idempotent duplicate.

## 5. Corrections

A correction is an event with `supersedes_event_id` set to an existing event in the same run.

1. The corrected re-export must mint a new `source_seq`.
2. The target must resolve; otherwise the event is rejected with
   `SUPERSEDES_TARGET_NOT_FOUND` (HTTP 422).
3. The original remains in the log. Both are visible to audit.
4. An event with no supersession target is a new event and must pass the schema.
5. Late corrections are bounded by `max_correction_replay` (Phase 2); a control action is
   never auto-reversed.

## 6. Schema versions

`schema_version` is per event type. This release supports version `1` for every type.
Producers and consumers support the current and previous version (N-1). Additive fields are
allowed within a major; breaking changes require a new major and an upcaster for replay.
The event log is never rewritten; snapshots record their schema version. The schema freezes
at the start of Phase 2.

The N-1 harness is exercised by `tests/integration/contract/test_event_contract.py` with a
synthetic v1/v2 pair, because v1 has no released predecessor.

## 7. Control events and approvals

Control events are **not accepted by the public gateway**. They are written by the control
writer after a bound approval is reserved and consumed. The database rejects a control event
unless:

- `approval_id` exists in the same run and the action type matches;
- the internal target and parameter hashes match the approval;
- an `approval_use` row exists, is consumed, and was reserved before expiry;
- the approver role is allowed for the action level and the requester is not the approver;
- the approval has not already produced a control event.

`approval_id` is forbidden on non-control events. See ADR-0006 for the full chain.

**Control-target correction rule.** A correction whose `supersedes_event_id` resolves to a
control event is rejected. The engine cannot reverse a human-approved stock write; the caller
must raise `reconciliation_required` instead. This is enforced at ingestion and covered by a
contract/database test.

## 8. Late events, corrections and the freeze

- An event is **late** when its `occurred_at` is at or below the source watermark. Late events
  are appended, classified and replayed through canonical order; they are never dropped.
- A **correction** must mint a new `source_seq` and set `supersedes_event_id` to a resolvable
  event in the same run. The original remains in the log.
- A late event with a new sequence is late but **not** a correction.
- The canonical effective stream drops superseded events; a chain resolves to its last
  correction. The deterministic diff, replay range and downstream hooks are recorded in
  `twin.correction`.
- After the freeze, any schema change requires a new manifest (`make freeze-events`), an
  accepted ADR and a version/upcaster. The manifest is checked by
  `tests/integration/contract/test_freeze.py`.

## 9. Examples

A receipt (observation):

```json
{
  "event_id": "0192f4c1-0000-7000-8000-000000000001",
  "run_id": "run-2026-01-05-a",
  "type": "receipt",
  "event_class": "observation",
  "occurred_at": "2026-01-05T08:15:00Z",
  "source_id": "wms.receiving",
  "source_seq": 10422,
  "schema_version": 1,
  "supersedes_event_id": null,
  "gtin": "01234567890123",
  "lot_id": "LOT-8842",
  "to_location": "DOCK-1",
  "qty": "12.000",
  "uom": "EA",
  "task_id": "hmac-sha256:7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a7f3a"
}
```

A decision event (approval) has no quantity:

```json
{
  "event_id": "0192f4c1-0000-7000-8000-000000000017",
  "run_id": "run-2026-01-05-a",
  "type": "approval",
  "event_class": "decision",
  "occurred_at": "2026-01-05T09:00:00Z",
  "source_id": "triage.approvals",
  "source_seq": 101,
  "schema_version": 1,
  "supersedes_event_id": null,
  "case_id": "0192f4c1-0000-7000-8000-0000000000c1",
  "approval_id": "0192f4c1-0000-7000-8000-0000000000a1",
  "action_level": "L3",
  "action_type": "quarantine",
  "policy_version": "policy.v1"
}
```

The full set of valid fixtures is in `tests/fixtures/events/`; invalid fixtures next to them
are used as negative tests.

## 10. Validation and drift

```bash
make test-contract     # schema + Pydantic + idempotency/correction/freeze rules
make schemas           # regenerate committed JSON Schema after a model change
make freeze-events     # regenerate schemas and the v1 freeze manifest
make test-golden       # canonical bytes and event hashes
```

CI fails if the committed schema differs from the generated schema
(`test_committed_schemas_match_generator`) or from the freeze manifest
(`test_freeze_manifest_covers_every_committed_event_schema`). Unknown fields, signed or float
quantities, non-UTC timestamps, forbidden keys and free-text fields are rejected by both
layers.

## 11. Hash scope

The event hash is SHA-256 over RFC 8785 JCS bytes of the envelope and payload, excluding
`ingested_at` and arrival metadata. Null optional fields are treated as absent. See
`docs/determinism.md` and ADR-0004.

## 12. Phase 8 note

The Phase 8 product and pilot work changes **no** event type, field, enum, schema version,
canonical hash or freeze-manifest entry. The WMS readers and writers, the scenario player, the
console and the maintenance operations all use the frozen v1 events and the existing decision
events. `make schemas` reports no drift; the Phase 8 report records the check.
