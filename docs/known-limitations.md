# IMMUNE Known Limitations — Phase 8

These limitations are published unchanged. They are not hidden by the demo or the pilot
package; they are carried into every review.

## Evaluation results (Phase 7, signed evidence)

| Result | Value | Gate |
|---|---|---|
| Primary holdout precision | **0.665049** (95% CI 0.618932–0.708738) | **fail** vs 0.80 |
| Primary holdout recall | **0.856250** (0.815625–0.893750) | pass |
| Count efficiency at the 1.0 budget | **−33.86%** (95% CI −56.76% to −12.04%) | **fail** |
| Profile-B precision | **0.548293**, recall **0.786458**; precision drop **11.6755 points** | **finding** vs the 10-point limit |
| Learning | learning-on/frozen/strong-baseline identical by construction; holdout **sealed** | **exploratory finding** |
| Reference workload | **4,378.983 s** (72.98 min) for 122,893 events + 172,801 ticks | **finding**; 600 s target missed |
| Stress/chaos | 50×/100× load and Docker notification/WMS-ack drills | **partial by owner deferral** |

The Phase 7 report remains the signed statistical evidence. Phase 8 does **not** re-score,
re-tune, reopen either holdout or claim the evaluation performance target. The demo evaluation
report is demo evidence only.

## Improvement program (Stage 0/A/C)

- **Owner sign-off (G2) recorded 2026-12-12.** The sign-off covers the local implementation,
  tests, diagnostics, full G1 gate, published negative findings and the local release/rollback
  record. B5/E3/E7 remain blocked or deferred; Docker notification/chaos, managed PITR, real-site
  WMS and external anchor evidence remain `not_run`; no holdout was reopened and no push, tag or
  release was made.
- The unmatched-case, duplicate, FN-coverage and family-contribution diagnostics are
  implemented and tested. They were run on the demo calibration dataset because the primary
  holdout artifacts are not available in this workspace. The published `412/274/138` primary
  cell is therefore **not** re-classified here; the report records the demo cell and the
  general reconciliation. No holdout was reopened.
- The precision sensitivity bounds are reported, not a precision claim. The upper bound
  assumes every unresolved case is a true positive and is never used as a result.
- Duplicate suppression (B1) is **not** enabled. A2 only measures the duplicate ceiling.
- A new detection holdout is **not generated**. Decision 2 authorizes one for a precision
  claim only after Stage A exits; the readiness config and access template exist, but A1–A5
  are not classified. The protocol is frozen and owner-signed; generation remains blocked.
- `read_events` now slices by append offset and the tick path uses a deadline heap for
  obligations. Golden, replay and recovery hashes are unchanged. The 14-day budget runs in
  CI. The 120-day reference re-run is **2,013.796 s** evaluation (plus 252.033 s generation),
  a **2.17x** improvement over the Phase 7 4,378.983 s but still **3.36x** above the 600 s
  target: published as a **finding**, not a pass.
- **B4 calibration is negative on the demo cell:** duplicate suppression has no effect because
  there are no duplicate-family cases; full task context lowers precision to 0.636364 and
  recall to 0.875. B5 remains blocked on a new holdout and the signed access record.
- **D5 count efficiency fails again:** the faithful equal-minute triage arm is **−74.11%** vs
  ABC (95% CI −80.49% to −66.67%) on seeds 42/43/101. The production policy is unchanged.
  The demo cell is underpowered; the oracle gap and hybrid are reported as diagnostics.
- B2 powered phantom-receipt recall and B3 real-site substitution quality are not reproduced
  here. The gap-safety test and adapter parity pass; the powered recall remains a finding.
- **E1 false-alarm study:** 7 false alarms across 5,541 legitimate events (1.263 per 1,000;
  7 unique keys, not duplicates of one case) on profile A/B. This is descriptive, not a
  production specificity claim.
- **E4/E5 learning result is invalid:** learning-on, frozen and strong-baseline arms are
  identical by construction; the report marks `result_valid: false`. Label diagnostics show
  8 labels, 1 censored case and no duplicate label IDs; no lift is claimed.
- **E6:** the audit frame now uses 47 eligible physical locations instead of 9 detected-case
  locations; the old frame remains as a comparison.
- **F3:** local file/stdout/webhook anchor sinks and chain verification pass; an external
  WORM/S3 Object Lock sink is `not_run`.
- **F7:** unresolved-age, evidence-completeness, family-rate, source-lag, value/minute and DR
  gauges and alert rules are added; managed PITR verification remains `not_run`.
- **F1/F2/F4/F5:** load, Docker chaos, managed PITR and real-site WMS evidence are `not_run`;
  fake-WMS and in-process chaos tests pass separately.
- **F6/F8:** the console decision form is deferred to post-pilot; zero-downtime swap is
  deferred and the full lot-expiry ledger is NO-GO now.
- **C4–C6 remain performance backlog.** C7 improved the reference workload but still misses
  600 s; further optimization needs a fresh profile of the current build and is a separate
  initiative. The sign-off publishes the finding rather than claiming the target.
- **G1 full gate passed** as a single `make verify-improvements` target on the host with the
  Compose PostgreSQL URL. Docker notification/chaos, managed PITR, real-site WMS and external
  anchor remain separate `not_run` evidence and are not inferred from the gate.
- External Stage F evidence (Docker drills, managed PITR, real-site WMS, external anchor)
  remains `not_run`; the program does not claim it.

## Demo and product

- The detector is the frozen innate-only pipeline. Phase 8 adds no detector family, no
  retraining and no V-detector/clonal evolution.
- The demo uses the synthetic simulator. It is deterministic and offline, but it is not a
  production data source.
- The console is read-only for stock-changing decisions. A decision form is a post-pilot
  increment; approvals remain API/CLI actions.
- Demo authentication is an explicit localhost header. The pilot uses generic OIDC; a
  vendor-specific identity provider is not bundled.
- The scenario player is demo-only and mounted only when `IMMUNE_ENV=demo`. It starts new runs
  on reset and never deletes events or audit rows.
- The demo runs one instance, one warehouse and one host. There is no broker, cluster,
  autoscaling or multi-tenant routing.

## Operations

- Managed PostgreSQL PITR is documented, not exercised here. The local `pg_dump`/`pg_restore`
  drill is the mandatory local evidence.
- The projection swap is a maintenance-window pointer swap with hash equality and rollback; it
  is **not** zero downtime.
- Retention is archive-before-delete with a separate maintenance credential. The application
  role never receives `DELETE`.
- The audit anchor file sink is local evidence. A pilot should use an external sink or managed
  immutable store; deleting both the database and the sink is outside the threat model.
- Docker-only and managed-service drills are `not_run` when their environment is absent. They
  never become a pass.

## Data and truth

- `sim_truth` is sealed by grants and remains evaluation-only. The engine and read-only roles
  cannot read it.
- The all-truth sweep reconstructs quantity and negative-available differences only. A full
  physical/observed lot-expiry ledger remains a separate truth-contract increment (ADR-0037).
- The detection holdout was opened and evaluated once; it must not be reopened without a new
  signed access record. The learning holdout remains sealed.
- The only personal-data exception is the approver identity in `audit.approval_identity`, which
  is never returned by a read endpoint or displayed in the console.
- The event contract v1 is frozen. Phase 8 changes no event type, field, enum or schema.
