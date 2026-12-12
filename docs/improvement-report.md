# IMMUNE Post-Phase 8 Improvement Report

**Version 1.2** · **2026-12-12**
**Status:** **Owner sign-off (G2) recorded 2026-12-12 for the local program.** The local
deliverables, tests and reports are accepted, together with the published negative findings.
The full G1 `make verify-improvements` gate passed as a single target on the host on 2026-12-12.
Docker notification/chaos, managed PITR, real-site WMS and external anchor drills remain
separate/`not_run`. B5/E3/E7 remain blocked/deferred and no holdout was reopened. The program code
is committed at `434a020`; no push, tag or release was made.

**Signed-off scope:** local implementation and evidence, full G1 gate, published negative results,
closed local release/rollback record. **Not signed off:** a precision/shift/learning holdout
claim, and the separate Docker/managed-PITR/real-site-WMS/external-anchor drills.

## 1. Baseline

| Field | Value |
|---|---|
| Phase 8 | Implemented locally; migration head `0019`; owner sign-off pending |
| Primary holdout precision | `0.665049` — fail |
| Primary holdout recall | `0.856250` — pass |
| Count efficiency | `−33.86%` — fail |
| Profile-B precision drop | `11.6755` points — finding |
| Reference workload | `4,378.983 s` — finding |
| Learning | Arms identical by construction; holdout sealed |
| External evidence | Docker, managed PITR, real-site WMS and external anchor `not_run` |

The opened detection holdout was **not** reopened. The learning holdout remains sealed.

## 2. Work-package results

| WP | Result | Evidence / note |
|---|---|---|
| P0.1–P0.3 | pass | Governance, frozen protocol `5318a2df…`, baseline snapshot; owner sign-off recorded |
| A1 | finding | Diagnostics implemented; demo cell classified; primary 412/274/138 blocked by missing artifacts |
| A2 | pass | Duplicate ceiling measured; no suppression enabled |
| A3 | pass | Precision bounds and metric invariants in CI |
| A4 | pass | Case-level calibration and decision curves |
| A5 | finding | FN/family tables implemented; primary 46 FN not reproducible |
| A6 | blocked | Readiness only; no new dataset/seal/unseal |
| B1 | finding | Duplicate-family policy implemented; demo has no duplicate leaks |
| B2 | finding | Gap safety passes; powered 10/30 recall not re-measured |
| B3 | finding | JSON/HTTP parity passes; full task context negative on demo |
| B4 | finding | Calibration iteration negative: dedup no effect; task context 0.636364 precision / 0.875 recall |
| B5 | blocked | New holdout not generated; A1/A5 and signed record pending |
| C1 | pass | Profiling script and baseline profile |
| C2 | pass | Event-log cursor; replay hashes unchanged |
| C3 | pass | Deadline heap; gap/recovery and exactly-once alarms |
| C4–C6 | deferred | No further optimization required for the published result; PostgreSQL batching is production-only |
| C7 | finding | 14-day budget pass (26.919 s sign-off run); 120-day reference **2,025.863 s** revalidation (previous 2,013.796 s), 600 s target missed |
| D1 | pass | Faithful qty/probability/value/action inputs |
| D2 | pass | Equal-minute budgets, spend/unspent and ABC-only control |
| D3 | pass | Oracle/cost-sensitive portfolio, truth confined to harness |
| D4 | pass | ABC hybrid reported separately with episode de-duplication |
| D5 | fail | **−74.11%** vs ABC (95% CI −80.49% to −66.67%); production policy unchanged |
| E1 | finding | 7 false alarms / 5,541 events (1.263 per 1,000), 7 unique keys; not one duplicate |
| E2 | not_run | Robust variance floors already exist; powered shift verification belongs to E3, which is blocked |
| E3 | blocked | New profile-B holdout not authorized/generated |
| E4 | pass (invalid result) | Arms are explicitly marked degenerate; no lift is claimed |
| E5 | pass (invalid result) | Label diagnostics: 8 labels, 1 censored, no duplicate IDs; arms invalid |
| E6 | pass | Eligible-location audit frame (47 locations vs 9 detected), IPW reported |
| E7 | deferred | Candidate expansion conditional on a valid E4/E5 comparison |
| F1/F2 | not_run | Docker/Compose load and chaos drills unavailable in this environment |
| F3 | pass local / not_run external | File/stdout/webhook sinks and anchor verification tested; external WORM sink pending |
| F4 | not_run | Managed PostgreSQL/PITR instance unavailable; local backup/restore drill passes separately |
| F5 | not_run | Real-site WMS and detection-quality shadow unavailable; fake-WMS harness tested |
| F6 | deferred | Decision 3: console decision form is post-pilot; console remains read-only |
| F7 | pass | New unresolved-age, evidence-completeness, family-rate, source-lag, value/minute and DR gauges; alert rules parse |
| F8 | decided | Zero-downtime swap deferred; lot-expiry ledger NO-GO now (ADR-0037 retained) |
| G1 | **pass** | Full `make verify-improvements` gate passed as a single target on the host on 2026-12-12; Docker/managed PITR/real-site WMS/external anchor are separate |
| G2 | **signed off** | Owner sign-off recorded 2026-12-12 for the local scope and published negative findings |
| G3 | pass | This report |
| G4 | closed locally | Release/rollback record closed; no push, tag or release |

## 3. Published negative results

- **B4:** duplicate suppression does not improve the demo cell (no duplicate-family cases).
  Full task context lowers precision to `0.636364` and recall to `0.875`.
- **D5:** faithful equal-minute triage is **−74.11%** vs ABC, CI lower bound negative. The
  production policy is unchanged. Oracle and hybrid values are diagnostics, not claims.
- **E1:** seven false alarms on the injection-free legitimate scenario across profile A/B
  seeds; they are seven unique keys, not duplicates of one case.
- **E4/E5:** the learning arms are identical by construction; the report is explicitly marked
  `result_valid: false`. No learning lift is claimed.
- **C7:** the 120-day reference is still 3.36× above 600 s. It is a finding, not a pass.

## 4. Verification

Local evidence (2026-12-12 sign-off run): Ruff/format clean (**305 files**); mypy **157 files**;
import-linter **6/6**; non-DB **472 passed, 95 deselected**; security **4 passed**; secret scan
clean; `pip-audit` no known vulnerabilities; OpenAPI **39=39**; `replay_equal=true`;
diagnostics/B4/D5 re-run; 14-day/100-SKU median **26.919 s** against the 60 s budget. DB
migrations/invariants, Phase 7/8, replay and the performance budget pass in the full gate. UI,
Docker/Compose, managed PITR, real-site WMS, external anchor and load/chaos are separate or
`not_run` and are not claimed. The earlier local evidence recorded 470 non-DB tests and an
18.067 s median; the 305-file/472-test run is the sign-off snapshot.

The full gate was then run on the host with the Compose PostgreSQL URL. It passed as a single
target; the operator-confirmed final line was:

```text
Improvement verification complete (Docker, managed PITR, real-site WMS and external anchor are separate).
```

The earlier attempt had stopped at `scripts/migrate_check.py` only because `IMMUNE_DATABASE_URL`
was unset; supplying the Compose URL resolved that prerequisite. A separate post-sign-off
`test-ui` run passed: `npm ci`, lint, typecheck, **28 frontend tests in 9 files**, production
build and **18** Python BFF/contract tests. Docker notification/chaos, managed PITR, real-site
WMS and external anchor drills remain separate `not_run` evidence.

## 5. Release and rollback

- **B1:** disabled by default in `configs/policy/case_identity.v1.yaml`; enabling it is a
  versioned config change and can be rolled back by setting `enabled: false` (no schema
  change, no history deletion).
- **D5:** production triage policy unchanged; the evaluation harness is additive. Rollback is
  simply using the previous evaluation/curve artifacts.
- **F3:** keep the existing file sink as the default; external sink rollout is a deployment
  config change with its own drill.
- **F7:** alert rules are additive; removing a rule is a normal deployment rollback.
- **Closed locally:** G2 owner sign-off recorded 2026-12-12. The full G1
  `make verify-improvements` gate passed as a single target; G4 release/rollback is closed locally
  with no push, tag or release. Docker notification/chaos, managed PITR, real-site WMS and
  external anchor drills remain separate `not_run` evidence.
- **No production policy change:** B1 remains disabled by default, D5 keeps the current triage
  policy, F3 keeps the file sink by default and F7 rules are additive.

## 6. Remaining backlog and closure reasoning

The owner signed off the **local** program, not the blocked or external items. The conservative
choices below are deliberate:

- **B5 (new detection holdout) remains blocked.** B4 is a negative calibration result
  (`decision: publish_negative_or_finding`); the pre-registered stop/go rule says not to open a
  new holdout to fish after a negative iteration. Stage A also did not exit because the primary
  `412/274/138` and 46 FN artifacts are absent from this workspace. No holdout was generated,
  opened or scored.
- **E3 (new profile-B holdout) remains blocked** for the same holdout and artifact reasons. The
  existing E1 false-alarm finding is descriptive; it is not a replacement shift result.
- **E7 (candidate expansion) remains deferred.** E4/E5 are explicitly invalid because the
  learning arms are identical by construction; expanding candidates before fixing that would
  produce another uninformative comparison.
- **F1/F2/F4/F5 remain `not_run`.** Docker/Compose, a managed PostgreSQL instance and a real WMS
  site are unavailable here. The local fake-WMS, in-process chaos and local backup/restore
  evidence do not substitute for the external drills.
- **F6 is post-pilot by decision 3.** The console stays read-only until the security-reviewed
  ADR, per-user identity, step-up/dual control and decision-form E2E tests exist.
- **C4–C6 remain performance backlog, not a gate.** C7 improved the 120-day reference from
  `4,378.983 s` to `2,013.796 s`, and a 2026-12-12 revalidation measured `2,025.863 s`; it still
  misses 600 s. Further work needs a fresh profile of the current build and is a separate
  performance initiative; blind optimization is not acceptable.
- **A1/A5 primary classification remains blocked** by missing published campaign artifacts. The
  diagnostics are implemented and demonstrated on the demo cell; they do not fabricate the
  primary counts and the opened holdout was not reopened.
- **G1 full gate passed** as a single `make verify-improvements` target on the host. Docker
  notification/chaos, managed PITR, real-site WMS and external anchor remain separate `not_run`
  evidence.
- **G4 is closed locally only.** No commit, push, tag or release was made in this turn.

## 7. Owner sign-off record

| Field | Record |
|---|---|
| Work package | G2 — independent review and owner sign-off |
| Decision | **Signed off** on 2026-12-12 by the project owner |
| Scope | Local implementation, tests, diagnostics, performance finding, negative findings, local release/rollback record |
| Excluded | B5/E3/E7 holdout claims, Docker notification/chaos, managed PITR, real-site WMS, external anchor, F6 post-pilot work |
| Conditions | Keep the opened detection holdout closed; keep the learning holdout sealed; publish all negative results unchanged; record external checks as `not_run`, never as a pass |
| Evidence | `artifacts/reports/improvements/G2/20261212T140729Z/`, `artifacts/reports/improvements/G1/20261212T150105Z/`, this report and `docs/improvement-governance.md` |
