# ADR-0027 — Pre-registration and one-time detection-holdout unseal

**Status:** Accepted · **Date:** 2026-12-08

## Context

Phase 3 sealed the detection holdout and Phase 4–6 never opened it. Phase 7 is the first
phase allowed to evaluate it, and the result is only defensible if the protocol, thresholds,
campaign matrix, arm and artifacts are frozen before any holdout metric exists.

## Decision

1. `configs/eval/phase7_protocol.v1.yaml` is the frozen protocol. Its canonical SHA-256 is
   recorded in the unseal record, the campaign manifest and the report. Changing a frozen
   value after unseal requires a new ADR and a new split.
2. The recall gate is derived from the Phase 4 powered calibration point estimate (0.842):
   `0.842 - 0.10 = 0.742`, rounded to the nearest 0.05 = **0.75**, above the 0.50 floor.
3. The powered holdout is the 30-day, 120-SKU, 40-injections-per-archetype scenario under
   the existing `detection_holdout` split and primary seed 2027; replication seeds are 2031
   and 2032. The old two-day slice remains sealed and unused.
4. `open_detection_holdout()` is the only opener. It requires a 64-character protocol hash,
   both `evaluation_owner` and `project_owner` sign-off, a matching dataset seal and frozen
   artifact hashes. It writes `DETECTION_UNSEAL.json` and a `HOLDOUT_ACCESS.log` entry.
5. Opening is one-way. A second open without a new record is refused. `assert_evaluable`
   keeps refusing every sealed split by default; only the explicit holdout campaign path
   passes the unseal check to the harness.
6. A refused attempt writes `detection_holdout_refused`; a successful open writes
   `detection_holdout_opened`; every campaign holdout read writes `detection_holdout_read`.

## Consequences

- Calibration, demo, detection-tournament and learning commands cannot read the holdout.
- The holdout is not part of the default CI matrix; `make eval-holdout` is a separate,
  signed command.
- The protocol identity fields stay empty until `holdout-prepare` and `holdout-bind`; binding
  is refused after an unseal record exists.
- A wrong manifest, truth hash, split hash, role or artifact refuses, never warns.

## References

`docs/phases/phase-7-evaluation-at-scale.md` §5.1, §6.1, §6.5; `docs/power-analysis.md`;
`src/immune/eval/splits.py`; `src/immune/eval/protocol.py`.
