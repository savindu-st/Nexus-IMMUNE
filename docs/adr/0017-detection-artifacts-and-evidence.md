# ADR-0017 — Detection boundary, artifacts, registry and evidence

**Status:** Accepted · **Date:** 2026-12-06 · **Phase:** 4

## Context

Phase 3 measured a mostly empty detector: only the phantom-receipt obligation path opened
cases, giving injection-only recall 0.125. Phase 4 adds innate rules, a Stage 1 baseline, a
Stage 2 detector zoo, calibration, a tournament and immutable alarm evidence. The event
contract is frozen at v1, `sim_truth` is sealed by grants, and the detection holdout must
remain unread.

Two boundaries are easy to violate accidentally:

- truth labels leaking into features, detector inputs or artifacts;
- detector code being able to mutate the online state or load executable artifacts.

## Decision

1. **Online/offline boundary.** Detectors are pure functions of a finalized feature vector
   and an immutable artifact: `score(features, artifact) -> DetectorResult`. Detector code
   imports only `immune.domain` and third-party numerical libraries. It never imports
   `immune.eval`, `sim_truth`, adapters, workers or the UI.
2. **Finalized windows only.** Features are computed over closed hourly, shift and daily
   windows. A window whose end is after the global watermark is never scored. Phase 4
   evaluation scores in batch after replay; the online path uses the same window identity
   and candidate rule, not a per-event model.
3. **Truth join is harness-only.** The evaluation harness joins `DetectorResult` rows to
   truth episodes after scoring. Labels are used for per-family calibrators, Brier/ECE and
   tournament metrics; they are never a feature, artifact field, alarm field or online
   input. `sim_truth` remains unavailable to engine roles.
4. **Detector result contract.** The fields in `DetectorResult` are the evidence contract:
   family, archetype, artifact ID, feature window IDs/versions, normalized feature values,
   bounded context, baseline context/shrinkage/effective sample/baseline value/variance
   floor, score/threshold/components, calibrated probability, event IDs, state revision and
   hash, policy version and an enumerated reason code. There is no free text.
5. **Immutable alarms.** An alarm has a deterministic ID and an immutable evidence body.
   Evidence cards carry the detector fields only when present; Phase 1–3 cards keep their
   canonical bytes and action-log hashes. Alarms are append-only in memory and in
   `triage.alarm`; update and delete are rejected by triggers.
6. **Content-addressed artifacts.** Artifact IDs are SHA-256 over canonical metadata and
   model parameters. Artifacts are immutable; promotion changes only a registry pointer.
   The default loader accepts JSON/parameter artifacts, verifies the content hash and fails
   closed. No pickle or executable artifact is loaded on the default path.
7. **Registry pointer.** `twin.detector_registry` holds one active artifact per
   `(family, scope)`; `twin.detector_promotion` is append-only promotion/rollback history.
   Rollback points the active pointer at the previous artifact; it never rewrites one.
8. **Task context is a port.** Scanned-GTIN-versus-task-GTIN detection uses an optional
   `TaskContext` adapter. Without context the rule is degraded and documented; the frozen
   v1 event contract is not changed.
9. **V detector is optional.** It is implemented deterministically but disabled by default.
   It can only be enabled by an accepted tournament result and a frozen configuration.
10. **Database boundary.** Migration `0014` adds detector/calibration/alarm tables.
    `immune_app` receives no DELETE and no truth access; `immune_readonly` and `immune_eval`
    receive SELECT; the simulator, control writer and audit roles receive no new access.
    There is no cross-schema foreign key from `triage.alarm` into `twin`; artifact IDs are
    opaque content hashes.

## Consequences

- Reproducibility is possible from the dataset manifest, feature schema hash, baseline
  artifact hash, family/calibration configuration hashes and code version.
- Truth cannot be read by the online path or the engine role; leakage tests and grants are
  the enforcement, not convention.
- The online default stays explainable: the Stage 1 residual family is primary and families
  that do not earn their place are disabled.
- A production WMS task-context adapter is required before the substitution rule is fully
  active. Until then the degraded mode is explicit.
- Model artifacts must export deterministic parameters. A family that cannot do so is a
  spike/ablation, not a default.

## References

- `docs/detection.md`
- ADR-0015 (simulator truth boundary), ADR-0016 (truth episodes, matcher, holdout)
- Architecture §6, §5.4–5.6
- `migrations/twin/versions/0014_detection.py`
